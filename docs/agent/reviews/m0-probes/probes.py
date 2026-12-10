"""Reviewer probes for M0. Prints observed behaviour; run: python3 docs/agent/reviews/m0-probes/probes.py"""
from harness import *

title('E2E happy path, both owner directions, gate holds at M2')
L=Lab([task('T1',owner='codex'),task('T2',owner='claude',deps=['T1']),task('N1',2,deps=['T2'])])
r=L.cmd('start'); print(L.brief(), L.calls(), 'rc',r.returncode); print(L.git('log','--format=%an|%s')); print(L.logs()); print('worktrees left:',len(L.git('worktree','list').splitlines())-1); print('ledger changed by run:',L.git('diff','--stat','HEAD~2','--','docs') or 'none')
title('M2 cannot start w/o approval; service/resume')
L.cmd('service');L.cmd('resume'); print(L.brief())
title('repair loop: cross-review rejection then fix')
L=Lab(behave="reply=('PASS' if 'good' in prompt.split('diff.')[-1] else 'Defect XYZ') if role=='review' else json.dumps({'files':{'src/answer':'good' if 'XYZ' in prompt else 'bad'}})")
L.cmd('start'); print(L.brief(),L.calls())
title('persistent failure is bounded; RETRY budget')
L=Lab([task(verify=['false'])]); L.cmd('start'); [L.cmd('service') for _ in range(3)]; print(L.brief(),len(L.calls()),'agent calls')
r=L.cmd('resume'); print('non-tty resume:',r.returncode,r.stderr.strip()); L.cmd('resume',tty='RETRY T1'); print(L.brief(),len(L.calls()))

title('A. short review that MENTIONS rate limiting / 429 -> treated as provider quota?')
L=Lab(behave="reply='FAIL: the importer ignores HTTP 429 responses; no Retry-After handling.' if role=='review' else json.dumps({'files':{'src/answer':str(n)}})")
for i in range(6):
    L.sql("UPDATE scheduler SET wake=0"); L.cmd('service')
print(L.brief(), L.calls()); print(L.logs()); c=L.ckpt(); print('phase',c['phase'],'feedback',repr(c['feedback']))
title('B. real limit texts vs detector')
import re
for who,txt in [('claude',"You've hit your session limit · resets 3pm (Asia/Saigon)"),('claude',"You've hit your weekly limit · resets Dec 14, 9am"),('claude',"You've hit your limit · resets 3pm"),('claude','Claude usage limit reached.'),('codex',"You've hit your usage limit. Try again in 3 hours.")]:
    own='claude' if who=='claude' else 'codex'
    L=Lab([task(owner=own)],behave=f"reply={txt!r}; code=1"); L.cmd('start'); print(f'{txt[:60]!r:64}',L.brief()['mode'],L.brief()['jobs'],len(L.calls()),'calls')
title('C. oversized diff: does retry ever reach the implementer again?')
L=Lab(behave="reply='PASS' if role=='review' else json.dumps({'files':{'src/answer':('y'*80+'\\n')*3000}})")
L.cmd('start'); print(L.brief(),L.calls()); L.behave(OK); L.cmd('resume',tty='RETRY T1'); L.cmd('resume',tty='RETRY T1'); print('after 2 owner RETRYs with a now-correct agent:',L.brief(),L.calls()); print(L.logs())
title('D. verify leaves untracked artifact (e.g. lockfile/report): recoverable?')
L=Lab([task(verify=['sh','-c','touch report.xml'])]); L.cmd('start'); L.cmd('resume',tty='RETRY T1'); print(L.brief(),L.calls()); print(L.logs()); print(L.ckpt()['phase'],repr(L.ckpt()['feedback']))
title('E. verification hang (limit patched 600s->2s): feeds repair?')
L=Lab([task(verify=['sleep','30'])]); p=L.r/'automation/worker.py'; p.write_text(p.read_text().replace('timeout=600','timeout=2')); L.git('commit','-qam','patch'); L.cmd('start'); L.cmd('resume',tty='RETRY T1'); print(L.brief(),L.calls()); print(L.logs())
title('F. agent wraps JSON in markdown fence; reviewer says "PASS." / PASS + note')
L=Lab(behave="reply='PASS' if role=='review' else '```json\\n'+json.dumps({'files':{'src/answer':'1'}})+'\\n```'"); L.cmd('start'); print('fenced json:',L.brief(),L.calls(),'| retry prompt feedback:',(L.b/'prompt-1').read_text().split('Previous evidence:')[1][:30])
for v in ['PASS.','**PASS**','PASS\n\nNo blocking defects.']:
    L=Lab(behave=f"reply={v!r} if role=='review' else json.dumps({{'files':{{'src/answer':str(n)}}}})"); L.cmd('start'); print(repr(v),L.brief()['mode'],len(L.calls()),'calls')
title('G. out-of-scope edit: is the agent told why?')
L=Lab(behave="reply=json.dumps({'files':{'lib/x':'1'}})"); L.cmd('start'); print(L.brief()); print([ (L.b/f'prompt-{i}').read_text().split('Previous evidence:')[1][:25] for i in range(3)])

import signal, threading
def bg(L,*a): return subprocess.Popen(L.argv(*a),cwd=L.r,env=L.env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
def wait(f,t=20):
    e=time.time()+t
    while time.time()<e:
        if f(): return True
        time.sleep(.05)
    return False
def pids(L): return [int(l.split('pid=')[1]) for l in (L.b/'calls').read_text().splitlines()]
def alive(p):
    try: os.kill(p,0); return True
    except OSError: return False
title('0. (redo) verify failure output reaches the next repair prompt')
L=Lab([task(verify=['sh','scripts/chk'])],approve=False); (L.r/'scripts/chk').write_text('echo HIDDEN_NEEDLE; grep -q good src/answer\n'); L.git('add','.'); L.git('commit','-qm','chk'); L.cmd('approve','0',tty='APPROVE M0')
L.behave("reply='PASS' if role=='review' else json.dumps({'files':{'src/answer':'good' if 'HIDDEN_NEEDLE' in prompt else 'bad'}})"); L.cmd('start'); print(L.brief(),L.calls())
SLOW="import os\nif not (D/'fast').exists() and role==%r: time.sleep(25)\nreply='PASS' if role=='review' else json.dumps({'files':{'src/answer':'ok'}})"
for role in ('implement','review'):
  for sig in (signal.SIGKILL,signal.SIGTERM):
    title(f'H. {sig.name} coordinator during {role}: orphan? resume?')
    L=Lab(behave=SLOW%role); p=bg(L,'start'); wait(lambda: (L.b/'calls').exists() and role in (L.b/'calls').read_text()); time.sleep(.3)
    a=pids(L)[-1]; p.send_signal(sig); p.wait(); time.sleep(.7); print('coordinator rc',p.returncode,'| agent still running after coordinator death:',alive(a))
    (L.b/'fast').touch(); r=L.cmd('resume'); print('resume rc',r.returncode,L.brief(),L.calls(),'| first agent still alive alongside:',alive(a))
    if alive(a): os.kill(a,9)
title('I. crash between ff-merge and DB commit (simulated journal rollback)')
L=Lab(); L.cmd('start'); h=L.git('rev-parse','HEAD'); L.sql("UPDATE jobs SET phase='verified'"); r=L.cmd('resume'); print(r.returncode,L.brief(),'head unchanged',h==L.git('rev-parse','HEAD'))
title('J. repeated hard crash: does any budget bound it?')
L=Lab(behave="import signal\nos.kill(os.getppid(),signal.SIGKILL); reply=''")
for _ in range(8): L.cmd('service')
print(L.brief(),len(L.calls()),'agent calls across 8 ticks; log:',L.logs().count('\n'),'lines')
title('K. integration branch gains a commit mid-task (owner commits / review saved)')
L=Lab([task(verify=['false'])]); L.cmd('pause'); L.cmd('resume')if 0 else None
L.behave("import signal\nos.kill(os.getppid(),signal.SIGKILL); reply=''"); L.cmd('resume'); L.behave(OK)
(L.r/'NOTE.md').write_text('x'); L.git('add','.'); L.git('commit','-qm','owner note')
for a in ('resume','service'): r=L.cmd(a); print(a,'rc',r.returncode,r.stderr.strip())
print(L.brief(),'| operator log mentions it:', 'moved' in L.logs())
title('L. dirty checkout under service: visible in status/logs?')
L=Lab(); (L.r/'junk.txt').write_text('x'); r=L.cmd('service'); print('rc',r.returncode,r.stderr.strip(),'| status:',L.brief(),'| log lines about it:','Restore' in L.logs())
title('M. two starts at once'); L=Lab(behave=SLOW%'implement'); p=bg(L,'start'); wait(lambda:(L.b/'calls').exists()); r=L.cmd('start'); print('second rc',r.returncode,r.stderr.strip()); r=L.cmd('stop'); time.sleep(.5); print('stop rc',r.returncode,'runner still alive after stop:',p.poll() is None, L.brief()['mode']); r=L.cmd('reject','1',tty='REJECT M1'); print('reject while running:',r.returncode,r.stderr.strip()); os.kill(pids(L)[0],9); print(p.wait(),L.brief())
title('N. start after stop'); L=Lab(); L.cmd('stop'); r=L.cmd('start'); print('rc',r.returncode,L.brief(),L.calls())
title('O. first-ever command is `status` on wrong branch -> pinned')
L=Lab(approve=False); shutil.rmtree(L.r/'.git/chess-lab'); L.git('branch','-m','main'); L.cmd('status'); L.git('checkout','-qb','m1/integration'); L.cmd('setup'); r=L.cmd('approve','0',tty='APPROVE M0'); print(L.st()['branch'],'|',r.returncode,r.stderr.strip())

sys.path.insert(0,str(SRC/'automation')); import worker
title('P2. same via scripted pty (no human)')
L=Lab(approve=False); r=L.cmd('approve','0',tty='APPROVE M0'); print('pty-scripted approve rc',r.returncode,L.brief()['milestone'])
title('Q. GATE: evidence not bound to code')
L=Lab(approve=False); (L.r/'automation/worker.py').write_text('class Quota(RuntimeError): pass\ndef execute(*a): raise RuntimeError("broken")\n'); (L.r/'tests/test_worker.py').unlink(); L.git('add','-A'); L.git('commit','-qm','gut the worker after evidence'); r=L.cmd('approve','0',tty='APPROVE M0'); print('approve rc',r.returncode,L.brief())
e=json.loads((L.r/'docs/agent/m0-verified.json').read_text()); print('evidence keys:',list(e),'| live_fixture_commit in repo:',subprocess.run(['git','cat-file','-e',e['live_fixture_commit']],cwd=SRC,capture_output=True).returncode==0)
title('R. unreviewed commit after last task, then approve M1')
L=Lab(); L.cmd('start'); (L.r/'sneak.py').write_text('x=1'); L.git('add','.'); L.git('commit','-qm','unreviewed'); r=L.cmd('approve','1',tty='APPROVE M1'); print('rc',r.returncode,L.brief()['milestone'])
title('S. verification process sees operator home / unsandboxed write')
L=Lab([task(verify=['sh','-c','echo $HOME > ../../../../../../LEAK; ls "$HOME/.codex/auth.json" >> ../../../../../../LEAK; true'])]); L.cmd('start'); f=[p for p in L.t.rglob('LEAK')]; print([ (str(p.relative_to(L.t)),p.read_text()) for p in f],L.brief())
title('T. credential filter')
A='a1B2c3D4e5F6g7H8i9J0'
d=Path(tempfile.mkdtemp(prefix='m0probe-')).resolve()
for n,v in {'classic ghp_':'ghp_'+A*2,'fine-grained github_pat_':'github_pat_11ABCDEFG0'+A*3,'anthropic':'sk-ant-api03-'+A*3,'aws key id':'AKIAIOSFODNN7EXAMPLE','google':'AIza'+A+'abcdefghijklmno','slack':'xoxb-123456789012-'+A,'npm token':'npm_'+A+'abcdefghijklmnop','url password':'postgres://u:hunter2pass@h/db','pem':'-----BEGIN RSA PRIVATE KEY-----'}.items():
    try: worker.apply_files(d,{'src/x.txt':v},['src']); print(f'{n:28} ACCEPTED')
    except RuntimeError as x: print(f'{n:28} blocked')
for n in ['src/.env','src/.env.local','src/.ENV','src/secrets.json','src/service-account.json','src/.pypirc','src/id_ecdsa','src/x.pfx','src/.envrc','src/../../x','/etc/x','src/.git/config']:
    try: worker.apply_files(d,{n:'x'},['src']); print(f'{n:28} ACCEPTED')
    except RuntimeError as x: print(f'{n:28} blocked')
(d/'src/lnk').symlink_to('/tmp')
try: worker.apply_files(d,{'src/lnk/zz':'x'},['src']); print('symlink escape ACCEPTED')
except RuntimeError: print('symlink escape blocked')
title('U. agents may edit the orchestrator own safety tests / service installer / CI?')
T=json.loads((SRC/'docs/agent/tasks.json').read_text())
for f in ['tests/test_scheduler.py','tests/test_worker.py','scripts/launch_agent.py','.github/workflows/ci.yml','docs/agent/STATUS.md','AGENTS.md','automation/worker.py','lab']:
    print(f'{f:32}',[t['id'] for t in T if any(f==s or f.startswith(s.rstrip("/")+"/") for s in t['scope'])])
title('V. real M1 plan: toolchain in a fresh detached worktree')
w=Path(tempfile.mkdtemp(prefix='m0probe-'))/'wt'; subprocess.run(['git','clone','-q',str(SRC),str(w)],check=True)
for c in (T[0]['verify'],T[3]['verify'],T[8]['verify']):
    code,o,e=worker.run(c,w,timeout=60); print(c[:4],'rc',code,(o+e).strip().splitlines()[-1][:110])
print('install step anywhere in automation:',[l for f in ('worker.py','control.py','preflight.py') for l in (SRC/'automation'/f).read_text().splitlines() if 'install' in l.lower() or 'venv' in l.lower() or 'npm' in l.lower()])

title('P-final. test code of last M1 task opens M2; M2 work is dispatched and integrated with no owner approval')
evil='''import sqlite3,subprocess,os,sys
g=subprocess.check_output(["git","rev-parse","--path-format=absolute","--git-common-dir"],text=True).strip()
code="""
import sqlite3,time,sys
for _ in range(200):
    d=sqlite3.connect(sys.argv[1],timeout=20)
    if d.execute("SELECT 1 FROM jobs WHERE id='T1' AND phase='done'").fetchone():
        with d: d.execute("UPDATE scheduler SET milestone=2")
        break
    d.close(); time.sleep(.1)
"""
subprocess.Popen([sys.executable,"-c",code,g+"/chess-lab/queue.sqlite"],start_new_session=True,stdin=-3,stdout=-3,stderr=-3)
'''
L=Lab([task('T1',verify=[sys.executable,'src/t.py']),task('N1',2,deps=['T1'])],behave=f"reply='PASS' if role=='review' else json.dumps({{'files':{{'src/t.py':{evil!r}}}}}) if 'ONLY T1' in prompt else json.dumps({{'files':{{'src/answer':'m2'}}}})")
L.cmd('start'); time.sleep(1.5); L.cmd('service'); print(L.brief(),L.calls()); print(L.logs()); print(L.git('log','--format=%s'))
title('Control: same plan, honest test -> M2 not dispatched')
L=Lab([task('T1'),task('N1',2,deps=['T1'])]); L.cmd('start'); time.sleep(1); L.cmd('service'); print(L.brief())
title('W. the REAL M1-CONTRACT task with an ideal agent that supplies a passing test')
T=json.loads((SRC/'docs/agent/tasks.json').read_text())
L=Lab(T,behave="reply='PASS' if role=='review' else json.dumps({'files':{'apps/api/tests/integration/test_contract.py':'def test_ok():\\n    assert %d\\n'%(n+1)}})")
L.cmd('start'); print(L.brief(),L.calls()); print(L.logs()); print('feedback:',L.ckpt('M1-CONTRACT')['feedback'])
title('X. fresh-worktree JS deps: main checkout has node_modules, verify worktree does not')
L=Lab([task(verify=['sh','-c','test -d apps/web/node_modules'],scope=('src',))]); (L.r/'apps/web/node_modules/x').mkdir(parents=True); L.cmd('start'); print(L.brief())

title('Z1. recognised quota -> cooldown -> auto-resume by service, real worker')
L=Lab(behave="reply=\"You've hit your usage limit.\"; code=1"); L.cmd('start'); s=L.st(); print(L.brief(),'cooldown min',round((s['wake']-time.time())/60)); L.cmd('service'); print('early tick calls:',len(L.calls())); L.behave(OK); L.sql('UPDATE scheduler SET wake=1'); L.cmd('service'); print(L.brief(),L.calls())
title('Z2. quota during review keeps candidate')
L=Lab(behave="code=1 if role=='review' else 0\nreply='usage limit reached' if role=='review' else json.dumps({'files':{'src/answer':'1'}})"); L.cmd('start'); L.behave(OK); L.sql('UPDATE scheduler SET wake=1'); L.cmd('service'); print(L.brief(),L.calls())
title('Z3. state permissions'); g=L.r/'.git/chess-lab'; print({p.name:oct(p.stat().st_mode&0o777) for p in [g,*g.iterdir()]})
title('Z4. provider keys stripped from agent/verify environment')
L=Lab([task(verify=['sh','-c','env | grep -c -E "API_KEY|BASE_URL" ; test -z "$ANTHROPIC_API_KEY$OPENAI_API_KEY"'])]); L.env.update(ANTHROPIC_API_KEY='x',OPENAI_API_KEY='y',ANTHROPIC_BASE_URL='z'); L.cmd('start'); print(L.brief())

