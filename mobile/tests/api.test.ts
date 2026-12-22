import { expect, test, vi } from "vitest";
import { ApiError, createApi } from "../src/api";
import { checkIn } from "../src/flow";

const reply = (status: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status });

function api(fetcher: typeof fetch, token: string | null = "gma_token") {
  return createApi("https://gym.test", () => token, fetcher);
}

const tap = {
  result: "checked_in",
  gym: "Fit",
  branch: "Main",
  first_name: "Asha",
  time: "07:30",
  reason: null,
  code: null,
};

test("signing in sends no token; later calls send it as a bearer token", async () => {
  const fetcher = vi.fn(async () => reply(200, { data: { token: "gma_new", full_name: "Asha", gyms: [] } }));
  const client = api(fetcher as unknown as typeof fetch);

  await client.signIn("a@example.com", "pw", "Pixel");
  await client.checkIn("gft_abcdefgh");

  const [first, second] = fetcher.mock.calls as unknown as [string, RequestInit][];
  expect(first[0]).toBe("https://gym.test/api/v1/auth/app-sign-in");
  expect((first[1].headers as Record<string, string>).Authorization).toBeUndefined();
  expect(JSON.parse(String(first[1].body))).toEqual({
    email: "a@example.com",
    password: "pw",
    device_name: "Pixel",
  });
  expect((second[1].headers as Record<string, string>).Authorization).toBe("Bearer gma_token");
});

test("a failed call carries the server's code and message", async () => {
  const fetcher = async () => reply(401, { error: { code: "invalid_credentials", message: "Invalid email or password." } });
  await expect(api(fetcher as unknown as typeof fetch).signIn("a@b.co", "x", "p")).rejects.toMatchObject({
    code: "invalid_credentials",
    status: 401,
    message: "Invalid email or password.",
  });
});

test("an unreachable server gives a plain message, not a stack trace", async () => {
  const fetcher = async () => {
    throw new TypeError("Network request failed");
  };
  const error = await api(fetcher as unknown as typeof fetch).me().catch((e) => e);
  expect(error).toBeInstanceOf(ApiError);
  expect(error.code).toBe("network");
  expect(error.message).toMatch(/could not reach/i);
});

test("check-in turns each answer into something the screen can show", async () => {
  const answer = (status: number, body: unknown) => api((async () => reply(status, body)) as unknown as typeof fetch);

  expect(await checkIn(answer(200, { data: tap }), "gft_abcdefgh")).toMatchObject({ kind: "done" });
  expect(await checkIn(answer(200, { data: { ...tap, result: "already_checked_in" } }), "c")).toMatchObject({
    kind: "done",
  });
  expect(
    await checkIn(answer(200, { data: { ...tap, result: "refused", reason: "Membership ended." } }), "c"),
  ).toMatchObject({ kind: "refused" });
  expect(await checkIn(answer(401, { error: { code: "not_authenticated", message: "Sign in again." } }), "c")).toEqual({
    kind: "sign_in_again",
  });
  expect(await checkIn(answer(404, { error: { code: "unknown_tag", message: "Ask the front desk." } }), "c")).toEqual({
    kind: "bad_tag",
    message: "Ask the front desk.",
  });
  expect(await checkIn(answer(409, { error: { code: "rate_limited", message: "Too many taps." } }), "c")).toEqual({
    kind: "error",
    message: "Too many taps.",
  });
});

test("a scanned QR is sent as such, and a tap defaults to nfc", async () => {
  const fetcher = vi.fn(async () => reply(200, { data: tap }));
  const client = api(fetcher as unknown as typeof fetch);

  await client.checkIn("gft_abcdefgh");
  await client.checkIn("gft_abcdefgh", "qr");

  const bodies = (fetcher.mock.calls as unknown as [string, RequestInit][]).map(([, init]) => JSON.parse(String(init.body)));
  expect(bodies).toEqual([
    { code: "gft_abcdefgh", via: "nfc" },
    { code: "gft_abcdefgh", via: "qr" },
  ]);
});
