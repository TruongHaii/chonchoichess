"""Subscription CLI calls. Agents get read-only tools and answer in a fixed schema."""
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
from zoneinfo import ZoneInfo

from processes import end, run

PROVIDERS = ('codex', 'claude')
OTHER = {'codex': 'claude', 'claude': 'codex'}
DEFAULT_WAIT, MAX_WAIT = 3600, 7 * 86400


# Read-only, limited to the checkout and system tools, and never asking for more: nobody is there to answer. `-s read-only` alone would expose the home folder.
CODEX_READS = ('-c', 'approval_policy="never"', '-c', 'default_permissions="lab"',
               '-c', 'permissions.lab.filesystem={":minimal"="read",":workspace_roots"="read"}')


# How each CLI reads files. Codex has only a shell: told that it cannot run commands, it reads nothing at all.
READING = {'codex': 'Read files with read-only shell commands such as cat, sed, ls and rg. Git, writes and the internet are not available.\n',
           'claude': 'Read files with your Read, Glob and Grep tools. You have no shell.\n'}


class Quota(RuntimeError):
    """The provider is unavailable until a later time. No repair attempt is used."""

    def __init__(self, provider, retry_after=None, reason='reported a provider limit'):
        super().__init__(f'{provider} {reason}')
        self.provider, self.retry_after = provider, retry_after


class ProviderError(RuntimeError):
    """The CLI failed or answered outside its schema. The candidate is not at fault."""


def schema(**properties):
    return dict(type='object', properties=properties, required=list(properties), additionalProperties=False)


EDITS = schema(files=dict(type='array', items=schema(path={'type': 'string'}, content={'type': ['string', 'null']})),
               summary={'type': 'string'})
VERDICT = schema(verdict={'type': 'string', 'enum': ['PASS', 'FAIL']},
                 findings={'type': 'array', 'items': {'type': 'string'}})

# "You've hit your session limit", "... weekly limit", "... usage limit", "Usage limit reached".
LIMIT = re.compile(
    r"(?:hit|reached) your (?:[\w'-]+ ){0,3}limit|(?:usage|session|weekly|monthly|daily|rate|hour|opus|sonnet|haiku|fable) limit (?:reached|exceeded)|"
    r'usage[_ ]limit[_ ]reached|rate[_ ]limit(?:ed|_error|_exceeded)?\b|too many requests|quota exceeded|'
    r'out of (?:extra )?usage|hit your spend cap|\b429\b', re.I)


def limit(diagnostic, now=None):
    """(limited, seconds). Pass CLI failures only, never a successful model answer."""
    if not LIMIT.search(diagnostic):
        return False, None
    now = now or datetime.now(timezone.utc)
    if found := re.search(r'(?:retry[-_]after(?:_seconds)?|resets_in_seconds)["\']?\s*[:=]\s*["\']?(\d+(?:\.\d+)?)', diagnostic, re.I):
        return True, math.ceil(float(found[1]))
    if found := re.search(r'resets_at["\']?\s*[:=]\s*["\']?(\d{10})', diagnostic):
        return True, max(0, int(found[1]) - int(now.timestamp()))
    units = dict(d=86400, h=3600, m=60, s=1)
    if found := re.search(r'(?:again|resets?) in ((?:\d+\s*(?:days?|hours?|minutes?|seconds?|[dhms])\b[ ,and]*)+)', diagnostic, re.I):
        return True, sum(int(n) * units[u.lower()] for n, u in re.findall(r'(\d+)\s*([dhms])', found[1], re.I))
    found = re.search(r'(?:resets?|again) (?:at )?(?:([A-Z][a-z]{2})[a-z]* (\d{1,2})(?:st|nd|rd|th)?(?:, \d{4})?(?:,| at)? )?(\d{1,2})(?::(\d\d))?\s*([ap]m)(?:\s*\(([\w/+-]+)\))?', diagnostic, re.I)
    if found:
        try:
            zone = ZoneInfo(found[6]) if found[6] else datetime.now().astimezone().tzinfo
            local = now.astimezone(zone)
            hour = int(found[3]) % 12 + (12 if found[5].lower() == 'pm' else 0)
            reset = local.replace(hour=hour, minute=int(found[4] or 0), second=0, microsecond=0)
            if found[1]:
                reset = reset.replace(month=datetime.strptime(found[1], '%b').month, day=int(found[2]))
                if reset < local - timedelta(days=1):
                    reset = reset.replace(year=reset.year + 1)
            elif reset <= local:
                reset += timedelta(days=1)
            return True, max(0, math.ceil((reset - local).total_seconds()))
        except (ValueError, KeyError):
            pass
    return True, None


TYPES = {'object': dict, 'array': list, 'string': str, 'null': type(None)}


def conform(value, shape):
    """Check the subset of JSON Schema used here. The CLIs promise it, but nothing relies on that."""
    names = shape['type'] if isinstance(shape['type'], list) else [shape['type']]
    if not isinstance(value, tuple(TYPES[n] for n in names)):
        raise ValueError(f'expected {names}')
    if 'enum' in shape and value not in shape['enum']:
        raise ValueError(f'{value!r} is not one of {shape["enum"]}')
    if isinstance(value, dict):
        if value.keys() != shape['properties'].keys():
            raise ValueError('unexpected or missing fields')
        for key, item in value.items():
            conform(item, shape['properties'][key])
    if isinstance(value, list):
        for item in value:
            conform(item, shape['items'])


def parse(text, shape):
    """Schema output is plain JSON. One surrounding code fence is tolerated."""
    body = re.sub(r'\A```(?:json)?\s*\n(.*)\n```\Z', r'\1', text.strip(), flags=re.S)
    data = json.loads(body)
    conform(data, shape)
    return data


def codex_errors(events):
    """Messages of error events. Prompts and file contents in the log are never searched."""
    found = []
    for line in events.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get('type') in ('error', 'turn.failed'):
            found.append(str(event.get('message') or (event.get('error') or {}).get('message') or ''))
    return '\n'.join(found)


def available(name, cwd, registry=None):
    """A CLI that is missing, broken or logged out is unavailable, so the counterpart takes over."""
    try:
        if name == 'claude':
            code, out, _ = run(['claude', 'auth', 'status'], cwd, timeout=30, registry=registry)
            auth = json.loads(out) if not code else {}
            return bool(auth.get('loggedIn') and auth.get('authMethod') == 'claude.ai' and auth.get('apiProvider') == 'firstParty')
        code, out, err = run(['codex', 'login', 'status'], cwd, timeout=30, registry=registry)
        return not code and 'Logged in using ChatGPT' in out + err
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return False


def invoke(name, cwd, prompt, shape, registry=None, timeout=1800):
    """Ask one provider for one structured answer. It can read its checkout and nothing else."""
    if name not in PROVIDERS:
        raise ValueError('unknown provider')
    if not available(name, cwd, registry):
        # The counterpart takes over, and the login is checked again later.
        raise Quota(name, reason='is not installed or needs its subscription login')
    prompt = READING[name] + prompt
    if name == 'claude':
        code, raw, errors = run(
            ['claude', '-p', '--restricted', '--strict-mcp-config', '--no-session-persistence', '--permission-mode',
             'dontAsk', '--tools', 'Read,Glob,Grep', '--output-format', 'json', '--json-schema', json.dumps(shape)],
            cwd, prompt, timeout, registry=registry)
        try:
            envelope = json.loads(raw)
        except ValueError:
            envelope = {}
        failed = bool(code or not isinstance(envelope, dict) or envelope.get('is_error') or envelope.get('subtype') != 'success')
        result = '' if failed else json.dumps(envelope.get('structured_output') or {}) if envelope.get('structured_output') else envelope.get('result') or ''
        diagnostic = str(envelope.get('result') or '') if isinstance(envelope, dict) and envelope else end(errors, 1000)
    else:
        with tempfile.TemporaryDirectory() as temp:
            reply, shape_file = Path(temp) / 'reply', Path(temp) / 'schema.json'
            shape_file.write_text(json.dumps(shape))
            code, raw, errors = run(
                ['codex', 'exec', '--ignore-user-config', '--ephemeral', *CODEX_READS, '--json', '--output-schema',
                 str(shape_file), '-o', str(reply), '-'], cwd, prompt, timeout, registry=registry)
            result = reply.read_text() if reply.exists() else ''
        failed = bool(code or not result.strip())
        diagnostic = codex_errors(raw)
    if failed:
        limited, wait = limit(diagnostic)
        if limited:
            raise Quota(name, wait)
        raise ProviderError(f'{name} did not complete the request (exit {code}): {diagnostic}')
    try:
        return parse(result, shape)
    except ValueError as error:
        raise ProviderError(f'{name} answered outside the required schema') from error
