import { afterEach, describe, expect, it, vi } from "vitest";
import { BackendClient } from "./client";
import { NotificationClient } from "./notification";

function clientWith(answer: () => Response) {
  const fetchMock = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => answer());
  const notification = new NotificationClient(
    new BackendClient({ baseUrl: "http://notification", fetchImpl: fetchMock as unknown as typeof fetch })
  );
  return { fetchMock, notification };
}

const ok = (body: unknown, status = 200) => () => new Response(JSON.stringify(body), { status });

describe("NotificationClient", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("test_fr_sub_01_subscribe_sends_token_and_target_only", async () => {
    const { fetchMock, notification } = clientWith(ok({ subscription_id: "s" }, 201));

    await notification.subscribe("jwt-1", "stop", "stop-1");
    await notification.setActive("jwt-1", "sub/1", false);
    await notification.unsubscribe("jwt-1", "sub/1");

    const calls = fetchMock.mock.calls.map(([url, init]) => ({
      url: String(url),
      method: init?.method,
      auth: (init?.headers as Record<string, string>).Authorization,
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
    }));
    expect(calls).toEqual([
      {
        url: "http://notification/api/v1/subscriptions",
        method: "POST",
        auth: "Bearer jwt-1",
        body: { target_type: "stop", target_id: "stop-1" },
      },
      {
        url: "http://notification/api/v1/subscriptions/sub%2F1",
        method: "PATCH",
        auth: "Bearer jwt-1",
        body: { active: false },
      },
      {
        url: "http://notification/api/v1/subscriptions/sub%2F1",
        method: "DELETE",
        auth: "Bearer jwt-1",
        body: undefined,
      },
    ]);
  });

  it("test_nfr_com_05_writes_time_out_after_1_s_without_retry", async () => {
    vi.useFakeTimers();
    // Never answers until the client aborts.
    const fetchMock = vi.fn(
      (_url: RequestInfo | URL, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () =>
            reject(Object.assign(new Error("aborted"), { name: "AbortError" }))
          );
        })
    );
    const notification = new NotificationClient(
      new BackendClient({ baseUrl: "http://notification", fetchImpl: fetchMock as unknown as typeof fetch })
    );

    const result = notification.subscribe("jwt-1", "line", "line-1").catch((error: unknown) => error);
    // TD-001: 1 s per attempt for a write, so a new database connection fits.
    await vi.advanceTimersByTimeAsync(999);
    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(1);

    expect(await result).toMatchObject({ code: "REQUEST_TIMEOUT", status: 0 });
    await vi.advanceTimersByTimeAsync(1000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("test_fr_sub_03_preferences_put_replaces_set", async () => {
    const { fetchMock, notification } = clientWith(ok({ event_types: ["delay"] }));

    await expect(notification.replacePreferences("jwt-1", ["delay"])).resolves.toEqual({
      event_types: ["delay"],
    });
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("http://notification/api/v1/notification-preferences");
    expect(init?.method).toBe("PUT");
    expect((init?.headers as Record<string, string>).Authorization).toBe("Bearer jwt-1");
    expect(JSON.parse(String(init?.body))).toEqual({ event_types: ["delay"] });
  });

  it("test_fr_sub_04_client_reads_and_replaces_time_windows", async () => {
    const window = { days: ["mon", "fri"], start: "07:00", end: "09:30" };
    const { fetchMock, notification } = clientWith(ok({ time_windows: [window] }));

    await expect(notification.getTimeWindows("jwt-1")).resolves.toEqual([window]);
    await expect(
      notification.replaceTimeWindows("jwt-1", [{ days: ["mon", "fri"], start: "07:00", end: "09:30" }])
    ).resolves.toEqual([window]);

    const calls = fetchMock.mock.calls.map(([url, init]) => ({
      url: String(url),
      method: init?.method ?? "GET",
      auth: (init?.headers as Record<string, string>).Authorization,
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
    }));
    expect(calls).toEqual([
      {
        url: "http://notification/api/v1/notification-preferences/time-windows",
        method: "GET",
        auth: "Bearer jwt-1",
        body: undefined,
      },
      {
        url: "http://notification/api/v1/notification-preferences/time-windows",
        method: "PUT",
        auth: "Bearer jwt-1",
        body: { time_windows: [window] },
      },
    ]);
  });

  it("test_nfr_com_05_windows_save_times_out_after_1_s_without_retry", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn(
      (_url: RequestInfo | URL, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () =>
            reject(Object.assign(new Error("aborted"), { name: "AbortError" }))
          );
        })
    );
    const notification = new NotificationClient(
      new BackendClient({ baseUrl: "http://notification", fetchImpl: fetchMock as unknown as typeof fetch })
    );

    const result = notification.replaceTimeWindows("jwt-1", []).catch((error: unknown) => error);
    await vi.advanceTimersByTimeAsync(999);
    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(1);

    expect(await result).toMatchObject({ code: "REQUEST_TIMEOUT", status: 0 });
    await vi.advanceTimersByTimeAsync(1000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("test_fr_not_06_notifications_page_with_limit_and_cursor", async () => {
    const { fetchMock, notification } = clientWith(ok({ items: [], next_cursor: null }));

    await notification.listNotifications("jwt-1");
    await notification.listNotifications("jwt-1", "abc=+/");

    const urls = fetchMock.mock.calls.map(([url]) => new URL(String(url)));
    expect(urls[0].pathname).toBe("/api/v1/notifications");
    expect(Object.fromEntries(urls[0].searchParams)).toEqual({ limit: "20" });
    // The opaque cursor is passed on unchanged.
    expect(Object.fromEntries(urls[1].searchParams)).toEqual({ limit: "20", cursor: "abc=+/" });
    for (const [, init] of fetchMock.mock.calls) {
      expect((init?.headers as Record<string, string>).Authorization).toBe("Bearer jwt-1");
    }
  });

  it("test_fr_not_06_unread_count_and_mark_read_requests", async () => {
    const { fetchMock, notification } = clientWith(ok({ unread: 3 }));

    await expect(notification.getUnreadCount("jwt-1")).resolves.toBe(3);
    await expect(notification.markReadUpTo("jwt-1", "2026-12-07T07:45:02.118420Z")).resolves.toBe(3);

    const calls = fetchMock.mock.calls.map(([url, init]) => ({
      url: String(url),
      method: init?.method ?? "GET",
      auth: (init?.headers as Record<string, string>).Authorization,
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
    }));
    expect(calls).toEqual([
      {
        url: "http://notification/api/v1/notifications/unread-count",
        method: "GET",
        auth: "Bearer jwt-1",
        body: undefined,
      },
      {
        url: "http://notification/api/v1/notifications/read",
        method: "POST",
        auth: "Bearer jwt-1",
        body: { up_to: "2026-12-07T07:45:02.118420Z" },
      },
    ]);
  });

  it("test_nfr_com_05_mark_read_times_out_after_1_s_without_retry", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn(
      (_url: RequestInfo | URL, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () =>
            reject(Object.assign(new Error("aborted"), { name: "AbortError" }))
          );
        })
    );
    const notification = new NotificationClient(
      new BackendClient({ baseUrl: "http://notification", fetchImpl: fetchMock as unknown as typeof fetch })
    );

    const result = notification.markReadUpTo("jwt-1", "2026-12-07T07:45:02Z").catch((error: unknown) => error);
    await vi.advanceTimersByTimeAsync(999);
    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(1);

    expect(await result).toMatchObject({ code: "REQUEST_TIMEOUT", status: 0 });
    await vi.advanceTimersByTimeAsync(1000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
