import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { PublicFormView, type PublicField } from "./PublicFormView";

const fields: PublicField[] = [
  { name: "email", label: "Email", type: "email", autoComplete: "username" },
  {
    name: "password",
    label: "Password",
    type: "password",
    autoComplete: "new-password",
  },
];

/** The room of the form's message is the last one: the fields come before it. */
function room(html: string) {
  return [...html.matchAll(/style="min-height:[^"]*"/g)].at(-1)?.[0];
}

function render(props: Partial<Parameters<typeof PublicFormView>[0]> = {}) {
  return renderToStaticMarkup(
    <PublicFormView
      title="A title"
      fields={fields}
      submitLabel="Go"
      busy={false}
      onSubmit={() => {}}
      {...props}
    />,
  );
}

describe("PublicFormView", () => {
  it("shows a labelled input for each field", () => {
    const html = render();
    expect(html).toContain("A title");
    expect(html).toContain('name="email"');
    expect(html).toContain('type="password"');
    expect(html).toMatch(/autocomplete="new-password"/i);
    expect(html).toContain("Go");
  });

  it("disables the button while busy", () => {
    expect(render({ busy: true })).toMatch(/<button[^>]*disabled/);
  });

  it("shows an error as an alert", () => {
    const html = render({ error: "Nope." });
    expect(html).toContain('role="alert"');
    expect(html).toContain("Nope.");
  });

  it("shows the done message instead of the form", () => {
    const html = render({ done: "Check your email." });
    expect(html).toContain("Check your email.");
    expect(html).not.toContain("<form");
  });

  it("shows the product name above the title", () => {
    expect(render()).toContain("CVForge");
  });

  it("keeps the same room for the error with and without one", () => {
    expect(room(render())).toBeDefined();
    expect(room(render({ error: "Nope." }))).toBe(room(render()));
  });

  it("keeps more room when the form says it has a longer message", () => {
    const rem = (lines: number) =>
      parseFloat(room(render({ errorLines: lines }))!.split(":")[1]);
    expect(rem(4)).toBeGreaterThan(rem(2));
  });

  it("has one main", () => {
    expect(render().match(/<main/g)).toHaveLength(1);
  });
});
