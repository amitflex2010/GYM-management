import { useState } from "react";
import { send } from "./api";
import { Chip, Section, submit, useAction, useResource } from "./ui";

export interface Plan {
  id: string;
  name: string;
  description: string | null;
  duration_value: number;
  duration_unit: "days" | "months";
  price: string;
  benefits: string[];
  branch_ids: string[];
  freeze_days_allowed: number;
  is_active: boolean;
}
interface Branch {
  id: string;
  name: string;
}

export const lasts = (plan: Plan) =>
  `${plan.duration_value} ${plan.duration_value === 1 ? plan.duration_unit.slice(0, -1) : plan.duration_unit}`;

export function Plans({ base, branches }: { base: string; branches: Branch[] }) {
  const plans = useResource<Plan[]>(`${base}/membership-plans?include_inactive=true`);
  const [editing, setEditing] = useState<Plan | null>(null);
  const { run, note } = useAction();

  const save = submit((form, element) => {
    const body = {
      name: form.get("name"),
      price: form.get("price"),
      duration_value: Number(form.get("duration_value")),
      duration_unit: form.get("duration_unit"),
      freeze_days_allowed: Number(form.get("freeze_days_allowed")),
      benefits: String(form.get("benefits"))
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean),
      branch_ids: form.getAll("branch_ids"),
    };
    void run(async () => {
      if (editing) await send("PATCH", `${base}/membership-plans/${editing.id}`, body);
      else await send("POST", `${base}/membership-plans`, body);
      setEditing(null);
      element.reset();
      await plans.reload();
    });
  });

  return (
    <Section title="Membership plans">
      {plans.error && <p role="alert">{plans.error}</p>}
      {plans.data?.length === 0 && <p className="empty">No plans yet. Add the first one below.</p>}
      <div className="cards">
        {plans.data?.map((plan) => (
          <article className="card" key={plan.id}>
            <header>
              <strong>{plan.name}</strong>
              {plan.is_active ? <Chip tone="good">On sale</Chip> : <Chip>Not sold</Chip>}
            </header>
            <p className="price">{plan.price}</p>
            <dl className="facts">
              <div>
                <dt>Lasts</dt>
                <dd>{lasts(plan)}</dd>
              </div>
              <div>
                <dt>Freeze days</dt>
                <dd>{plan.freeze_days_allowed}</dd>
              </div>
              <div>
                <dt>Valid at</dt>
                <dd>
                  {plan.branch_ids.length
                    ? branches
                        .filter((b) => plan.branch_ids.includes(b.id))
                        .map((b) => b.name)
                        .join(", ")
                    : "every branch"}
                </dd>
              </div>
            </dl>
            {plan.benefits.length > 0 && (
              <p className="chips">
                {plan.benefits.map((b) => (
                  <Chip key={b}>{b}</Chip>
                ))}
              </p>
            )}
            <div className="actions">
              <button onClick={() => setEditing(plan)}>Edit</button>
              <button
                onClick={() =>
                  void run(async () => {
                    await send("PATCH", `${base}/membership-plans/${plan.id}`, {
                      is_active: !plan.is_active,
                    });
                    await plans.reload();
                  })
                }
              >
                {plan.is_active ? "Stop selling" : "Sell again"}
              </button>
            </div>
          </article>
        ))}
      </div>
      {/* The key resets the fields when a different plan is picked. */}
      <form className="card form-grid" onSubmit={save} key={editing?.id ?? "new"}>
        <h3 className="span">{editing ? `Edit ${editing.name}` : "New plan"}</h3>
        <p className="span">Changes apply to future sales. Memberships already sold keep their terms.</p>
        <label>
          Plan name <input name="name" defaultValue={editing?.name} required maxLength={100} />
        </label>
        <label>
          Price{" "}
          <input
            name="price"
            type="number"
            min="0"
            step="0.01"
            defaultValue={editing?.price}
            required
          />
        </label>
        <label>
          Lasts{" "}
          <input
            name="duration_value"
            type="number"
            min="1"
            defaultValue={editing?.duration_value ?? 1}
            required
          />
        </label>
        <label>
          Unit{" "}
          <select name="duration_unit" defaultValue={editing?.duration_unit ?? "months"}>
            <option value="months">months</option>
            <option value="days">days</option>
          </select>
        </label>
        <label>
          Freeze days allowed{" "}
          <input
            name="freeze_days_allowed"
            type="number"
            min="0"
            max="366"
            defaultValue={editing?.freeze_days_allowed ?? 0}
            required
          />
        </label>
        <label>
          Benefits, one per line{" "}
          <textarea name="benefits" rows={3} defaultValue={editing?.benefits.join("\n")} />
        </label>
        <div className="span checks">
          Valid at (none ticked means every branch):
          {branches.map((b) => (
            <label key={b.id}>
              <input
                type="checkbox"
                name="branch_ids"
                value={b.id}
                defaultChecked={editing?.branch_ids.includes(b.id)}
              />{" "}
              {b.name}
            </label>
          ))}
        </div>
        <button>{editing ? "Save plan" : "Add plan"}</button>
        {editing && (
          <button type="button" onClick={() => setEditing(null)}>
            Cancel
          </button>
        )}
      </form>
      {note}
    </Section>
  );
}
