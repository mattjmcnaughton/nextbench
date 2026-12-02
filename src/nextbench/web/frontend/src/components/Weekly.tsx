import { useState } from "react";
import { useDraftField } from "../hooks/useDraftField";
import { type Command, type Goal, type Snapshot, isMonday, shiftWeek } from "../lib/api";

export function Weekly({ snapshot, command }: { snapshot: Snapshot; command: Command }) {
  const [week, setWeek] = useState(snapshot.current_week);
  const [text, setText] = useState("");
  const [project, setProject] = useState("");
  if (project && !snapshot.projects.some((p) => p.id === project)) setProject("");
  const [carryWeek, setCarryWeek] = useState(shiftWeek(week, 7));
  const [chosen, setChosen] = useState<string[]>([]);
  const [dragged, setDragged] = useState<string | null>(null);
  const goals = snapshot.weekly_goals.filter((g) => g.week_start_on === week);
  const unfinished = goals.filter((g) => !g.completed_at);
  const chosenUnfinished = chosen.filter((id) => unfinished.some((g) => g.id === id));
  return (
    <section className="panel weekly">
      <div className="listhead">
        <div className="list-title">
          <h2>A week with intention.</h2>
          <span className="count">
            {goals.filter((g) => g.completed_at).length} of {goals.length} complete
          </span>
        </div>
        <p className="copy">
          A short list of outcomes. Linked projects are context, not automatic progress.
        </p>
        <div className="week-picker">
          <button
            type="button"
            aria-label="Previous week"
            onClick={() => {
              setWeek(shiftWeek(week, -7));
              setChosen([]);
            }}
          >
            ←
          </button>
          <label>
            Week of Monday
            <input
              type="date"
              value={week}
              onChange={(e) => {
                if (isMonday(e.target.value)) {
                  setWeek(e.target.value);
                  setChosen([]);
                }
              }}
            />
          </label>
          <button
            type="button"
            aria-label="Next week"
            onClick={() => {
              setWeek(shiftWeek(week, 7));
              setChosen([]);
            }}
          >
            →
          </button>
          <button
            type="button"
            onClick={() => {
              setWeek(snapshot.current_week);
              setChosen([]);
            }}
          >
            Current week
          </button>
        </div>
      </div>
      <div className="detail-inner">
        <ul className="tasks">
          {snapshot.weekly_goals.map((goal) => {
            const index = goals.findIndex((g) => g.id === goal.id);
            return (
              <li
                key={goal.id}
                hidden={goal.week_start_on !== week}
                draggable
                onDragStart={() => setDragged(goal.id)}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  if (dragged && dragged !== goal.id)
                    void command("move_goal", { goal_id: dragged, before_goal_id: goal.id });
                  setDragged(null);
                }}
              >
                <GoalRow goal={goal} snapshot={snapshot} command={command} />
                <div className="goal-order">
                  <button
                    type="button"
                    disabled={index === 0}
                    aria-label={`Move goal up: ${goal.text}`}
                    onClick={() =>
                      command("move_goal", {
                        goal_id: goal.id,
                        before_goal_id: goals[index - 1].id,
                      })
                    }
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    disabled={index === goals.length - 1}
                    aria-label={`Move goal down: ${goal.text}`}
                    onClick={() =>
                      command("move_goal", {
                        goal_id: goal.id,
                        before_goal_id: goals[index + 2]?.id ?? null,
                      })
                    }
                  >
                    ↓
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
        {!goals.length && (
          <div className="empty">
            <h3>Leave room for a good week.</h3>
            <p>
              Add the outcomes you want to work toward. You can link a project, or leave it open.
            </p>
          </div>
        )}
        <form
          className="inline-form"
          onSubmit={async (e) => {
            e.preventDefault();
            if (
              await command("create_goal", {
                week_start_on: week,
                text,
                project_id: snapshot.projects.some((p) => p.id === project) ? project : null,
              })
            )
              setText((current) => (current === text ? "" : current));
          }}
        >
          <input
            aria-label="New weekly goal"
            required
            value={text}
            placeholder="What would make this week worthwhile?"
            onChange={(e) => setText(e.target.value)}
          />
          <select
            aria-label="Project for new goal"
            value={project}
            onChange={(e) => setProject(e.target.value)}
          >
            <option value="">No project link</option>
            {snapshot.projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          <button type="submit" className="primary">
            Add goal
          </button>
        </form>
        {!!unfinished.length && (
          <section className="block">
            <h3>Carry unfinished goals forward</h3>
            <p className="copy">
              Copy selected goals to a later Monday. The originals stay in this week.
            </p>
            <div className="carry-options">
              {unfinished.map((g) => (
                <label key={g.id}>
                  <input
                    type="checkbox"
                    checked={chosen.includes(g.id)}
                    onChange={(e) =>
                      setChosen((ids) =>
                        e.target.checked ? [...ids, g.id] : ids.filter((id) => id !== g.id),
                      )
                    }
                  />
                  {g.text}
                </label>
              ))}
            </div>
            <form
              className="inline-form"
              onSubmit={async (e) => {
                e.preventDefault();
                if (
                  await command("carry_forward", {
                    goal_ids: chosenUnfinished,
                    week_start_on: carryWeek,
                  })
                )
                  setChosen([]);
              }}
            >
              <label>
                Copy to Monday
                <input
                  required
                  type="date"
                  min={shiftWeek(week, 7)}
                  value={carryWeek}
                  onChange={(e) => setCarryWeek(e.target.value)}
                />
              </label>
              <button
                type="submit"
                disabled={!chosenUnfinished.length || !isMonday(carryWeek) || carryWeek <= week}
              >
                Copy selected goals
              </button>
            </form>
          </section>
        )}
      </div>
    </section>
  );
}

function GoalRow({
  goal,
  snapshot,
  command,
}: { goal: Goal; snapshot: Snapshot; command: Command }) {
  const text = useDraftField(goal.text);
  const project = useDraftField<string | null>(
    snapshot.projects.some((p) => p.id === goal.project_id) ? goal.project_id : null,
  );
  if (project.value && !snapshot.projects.some((p) => p.id === project.value)) project.set(null);
  const [busy, setBusy] = useState(false);
  return (
    <div className={`task ${goal.completed_at ? "done" : ""}`}>
      <input
        type="checkbox"
        aria-label={`Complete goal: ${goal.text}`}
        checked={!!goal.completed_at}
        onChange={(e) =>
          command("update_goal", { goal_id: goal.id, fields: { completed: e.target.checked } })
        }
      />
      <form
        className="task-content"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          const sent = { text: text.value, project: project.value };
          const fields = {
            ...(text.dirty ? { text: sent.text } : {}),
            ...(project.dirty ? { project_id: sent.project } : {}),
          };
          if (
            await command("update_goal", {
              goal_id: goal.id,
              fields,
            })
          ) {
            if ("text" in fields) text.accept(sent.text);
            if ("project_id" in fields) project.accept(sent.project);
          }
          setBusy(false);
        }}
      >
        <input
          required
          aria-label="Goal text"
          value={text.value}
          onChange={(e) => text.set(e.target.value)}
        />
        <select
          aria-label="Goal project"
          value={project.value ?? ""}
          onChange={(e) => project.set(e.target.value || null)}
        >
          <option value="">No project link</option>
          {snapshot.projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
        {(text.dirty || project.dirty) && (
          <button type="submit" disabled={busy}>
            Save goal
          </button>
        )}
      </form>
      <button
        className="text-button"
        type="button"
        aria-label={`Delete goal: ${goal.text}`}
        onClick={() => command("delete_goal", { goal_id: goal.id })}
      >
        ×
      </button>
    </div>
  );
}
