import { screen, waitFor } from '@testing-library/react';
import { act } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { health, open, serve } from './helpers';

const site = () => serve({ 'GET /health': () => ({ body: { ...health, mode: 'public' } }) });

describe('installing the app (chonchoichess.com/download)', () => {
  it('explains both phones in Vietnamese, without any store', async () => {
    site();
    open('/download');
    expect(await screen.findByRole('heading', { name: 'Cài Chốn Chơi Chess lên điện thoại' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Android (Chrome)' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'iPhone và iPad (Safari)' })).toBeTruthy();
    expect(screen.getByText(/Thêm vào MH chính/)).toBeTruthy();
    expect(screen.getByText(/Mở dưới dạng ứng dụng web/)).toBeTruthy();  // otherwise iPhone adds a plain bookmark
    expect(screen.getByText(/Không cần App Store hay CH Play/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Cài ứng dụng' })).toBeNull();  // Chrome has not offered it
    expect(screen.getByText(/Chrome không hiện nút khi ứng dụng đã được cài trên máy này/)).toBeTruthy();
  });

  it('confirms the installation', async () => {
    site();
    open('/download');
    await screen.findByRole('heading', { name: 'Android (Chrome)' });
    act(() => { window.dispatchEvent(new Event('appinstalled')); });
    expect(await screen.findByText(/Đã cài xong/)).toBeTruthy();
    expect(screen.queryByText(/Chrome không hiện nút/)).toBeNull();
  });

  it('installs with one press when Chrome offers it', async () => {
    site();
    const { user } = open('/download');
    await screen.findByRole('heading', { name: 'Android (Chrome)' });
    const prompt = vi.fn(async () => {});
    const offer = Object.assign(new Event('beforeinstallprompt', { cancelable: true }), { prompt, userChoice: Promise.resolve({ outcome: 'accepted' }) });
    act(() => { window.dispatchEvent(offer); });
    expect(offer.defaultPrevented).toBe(true);  // the page shows its own button instead of Chrome's banner
    await user.click(await screen.findByRole('button', { name: 'Cài ứng dụng' }));
    expect(prompt).toHaveBeenCalledOnce();
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Cài ứng dụng' })).toBeNull());
    expect(screen.queryByText(/Chrome không hiện nút/)).toBeNull();  // not while an offer was just used
  });

  it('is in English too', async () => {
    site();
    const { user } = open('/download');
    await user.click(await screen.findByRole('button', { name: 'Switch to English' }));
    expect(await screen.findByRole('heading', { name: 'Install Chốn Chơi Chess on your phone' })).toBeTruthy();
    expect(screen.getByText(/Add to Home Screen/)).toBeTruthy();
  });
});
