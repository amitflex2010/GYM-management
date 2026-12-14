import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemberWorkouts, Workouts } from "./Workouts";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const item = (name: string) => ({
  exercise_id: name,
  name,
  sets: 3,
  reps: "10",
  duration_seconds: null,
  weight_kg: null,
  rest_seconds: null,
  notes: null,
});
const member = {
  member_code: "M000001",
  full_name: "Asha",
  today: "2027-01-03",
  current: {
    id: "a1",
    plan_id: "p1",
    plan_name: "Starter",
    version: 1,
    started_on: "2027-01-01",
    ended_on: null,
    assigned_by_name: "Coach",
    end_reason: null,
    goal: null,
    newer_version: true,
    days: [{ name: "Full body", items: [item("Squat"), item("Row")] }],
  },
  history: [],
  logs: [],
  weeks: [],
  measurements: [],
};

function fakeApi() {
  const fetch = vi.fn(async (path: string, _init?: RequestInit) => {
    const url = path.split("?")[0];
    let data: unknown = [];
    if (url.endsWith("/exercises"))
      data = [{ id: "e1", name: "Squat", is_active: true, editable: true }];
    else if (url.includes("/members/m1/")) data = member;
    return new Response(JSON.stringify({ data }));
  });
  vi.stubGlobal("fetch", fetch);
  return () =>
    fetch.mock.calls
      .filter(([, init]) => init?.method && init.method !== "GET")
      .map(([url, init]) => [init!.method, url, JSON.parse(String(init!.body))]);
}

test("a workout is recorded with what was skipped, and the new version can be given", async () => {
  const writes = fakeApi();
  render(<MemberWorkouts base="/tenants/g1" memberId="m1" />);

  fireEvent.click(await screen.findByRole("checkbox", { name: "Row" }));
  fireEvent.change(screen.getByLabelText("Date"), { target: { value: "2027-01-02" } });
  fireEvent.click(screen.getByRole("button", { name: "Record workout" }));

  await vi.waitFor(() => expect(writes()).toHaveLength(1));
  expect(writes()[0]).toEqual([
    "POST",
    "/api/v1/tenants/g1/members/m1/workouts/logs",
    {
      assignment_id: "a1",
      day_number: 1,
      performed_on: "2027-01-02",
      skipped: [2],
      effort: null,
      feedback: null,
    },
  ]);
  fireEvent.click(screen.getByRole("button", { name: "Give the new version" }));
  await vi.waitFor(() => expect(writes()).toHaveLength(2));
  expect(writes()[1][2]).toEqual({ workout_plan_id: "p1" });
});

test("a plan is built from days and library exercises", async () => {
  const writes = fakeApi();
  render(<Workouts gymId="g1" isTrainer={false} />);
  fireEvent.click(await screen.findByRole("button", { name: "New plan" }));

  fireEvent.change(screen.getByLabelText("Plan name"), { target: { value: "Legs" } });
  const save = screen.getByRole("button", { name: "Save plan" }) as HTMLButtonElement;
  expect(save.disabled).toBe(true);
  await screen.findByRole("option", { name: "Squat" });
  fireEvent.change(screen.getByLabelText("Add exercise"), { target: { value: "e1" } });
  fireEvent.click(save);

  await vi.waitFor(() => expect(writes()).toHaveLength(1));
  const [method, url, body] = writes()[0];
  expect([method, url]).toEqual(["POST", "/api/v1/tenants/g1/workout-plans"]);
  expect(body.days[0].items[0]).toMatchObject({ exercise_id: "e1", sets: 3, reps: "10" });
  expect(body.days[0].items[0]).not.toHaveProperty("name");
});
