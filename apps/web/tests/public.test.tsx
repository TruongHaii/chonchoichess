import { screen, waitFor } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { failure, gameRoutes, health, id, open, PLAN, type Routes, serve } from './helpers';

const site = (mode: 'public' | 'local', more: Routes = {}): Routes => ({ 'GET /health': () => ({ body: { ...health, mode } }), ...gameRoutes(), ...more });

describe('public site (milestone 5)', () => {
  it('offers no AI guide, resource page, full export or player deletion, only the visitor own game', async () => {
    serve(site('public'));
    open(`/study?game=${id}`);
    expect(await screen.findByText('Dữ liệu của bạn')).toBeTruthy();
    expect(screen.queryByRole('tab', { name: 'Trợ lý AI' })).toBeNull();
    expect(screen.getByRole('tab', { name: 'Công cụ' })).toBeTruthy();
    expect(document.querySelector('a[href="/resources"]')).toBeNull();
    expect(document.querySelector('a[href="/api/v1/export"]')).toBeNull();
    expect(screen.getByRole('button', { name: 'Xóa ván đang mở' })).toBeTruthy();
    expect(screen.getByText(/chỉ thuộc trình duyệt này và bị xóa sau 30 ngày/)).toBeTruthy();
  });

  it('keeps every feature on the owner site', async () => {
    serve(site('local'));
    open(`/study?game=${id}`);
    expect(await screen.findByRole('tab', { name: 'Trợ lý AI' })).toBeTruthy();
    expect(screen.getByText('Dữ liệu trên máy này')).toBeTruthy();
    expect(document.querySelector('a[href="/resources"]')).toBeTruthy();
    expect(document.querySelector('a[href="/api/v1/export"]')).toBeTruthy();
  });

  it('opens with the name of the player only: no lead, no hint and no PGN links', async () => {
    serve(site('public'));
    open('/');
    expect(await screen.findByRole('link', { name: 'Quyền riêng tư' })).toBeTruthy();
    expect(screen.getByLabelText(/USERNAME/)).toBeTruthy();
    for (const gone of [/Dự án độc lập/, /Xem lại các ván đã kết thúc/, /Chỉ dùng hồ sơ công khai/, 'Nhập một ván PGN', 'Mở các ván đã nhập']) expect(screen.queryByText(gone)).toBeNull();
  });

  it('keeps the lead, the hint and the PGN links on the owner site', async () => {
    serve(site('local'));
    open('/');
    expect(await screen.findByText('Nhập một ván PGN')).toBeTruthy();
    expect(screen.getByText('Mở các ván đã nhập')).toBeTruthy();
    expect(screen.getByText(/Dự án độc lập/)).toBeTruthy();
    expect(screen.getByText(/Chỉ dùng hồ sơ công khai/)).toBeTruthy();
    expect(screen.getByText(/Xem lại các ván đã kết thúc với Stockfish chạy ngay trên máy của bạn/)).toBeTruthy();
  });

  it('says what it keeps, on its own privacy page', async () => {
    serve(site('public'));
    const { user } = open('/');
    await user.click(await screen.findByRole('link', { name: 'Quyền riêng tư' }));
    expect(await screen.findByRole('heading', { name: 'Quyền riêng tư' })).toBeTruthy();
    expect(screen.getByText(/không bao giờ hỏi mật khẩu/)).toBeTruthy();
    expect(screen.getByText(/bị xóa sau 30 ngày không ghé thăm/)).toBeTruthy();
    expect(screen.getByText(/không ghi địa chỉ IP/)).toBeTruthy();
  });

  it('offers no AI explanation of the study plan, and no export of the guide', async () => {
    serve(site('public', { 'GET /players/alpha/plan': () => ({ body: PLAN }), 'GET /players/alpha/practice': () => ({ body: { items: [], added: 0 } }) }));
    open('/players/alpha/practice');
    expect(await screen.findByText(/Chỉ thuộc trình duyệt này/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Nhờ trợ lý giải thích kế hoạch' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Tải về (JSON)' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Xóa bài luyện' })).toBeTruthy();
  });

  it('explains its own limit with the time to wait, not as a pause asked by Chess.com', async () => {
    serve(site('public', { 'POST /players/import': () => failure('TOO_MANY_REQUESTS', 429, { retryAfter: 42 }, true) }));
    const { user } = open('/');
    await user.type(await screen.findByLabelText(/USERNAME/), 'alpha');
    await user.click(screen.getByRole('button', { name: 'Xem ván đấu' }));
    await waitFor(() => expect(screen.getByText('Bạn đã gửi quá nhiều yêu cầu. Hãy thử lại sau 42 giây.')).toBeTruthy());
  });
});
