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
});
