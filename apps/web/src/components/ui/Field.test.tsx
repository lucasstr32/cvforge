import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Field, MessageLine } from "./Field";

const room = (html: string) => /min-height:([\d.]+rem)/.exec(html)?.[1];

describe("Field", () => {
  it("ties the label and the message to the input", () => {
    const html = renderToStaticMarkup(
      <Field label="Email" name="email" error="Enter an email." />,
    );
    const inputId = /<input[^>]* id="([^"]+)"/.exec(html)?.[1];
    const messageId = /aria-describedby="([^"]+)"/.exec(html)?.[1];
    expect(inputId).toBeTruthy();
    expect(html).toContain(`<label for="${inputId}">Email</label>`);
    expect(html).toContain(`id="${messageId}"`);
    expect(html).toContain('aria-invalid="true"');
    expect(html).toContain('role="alert"');
  });

  it("is not marked as wrong, and raises no alert, without an error", () => {
    const html = renderToStaticMarkup(<Field label="Email" name="email" />);
    expect(html).not.toContain("aria-invalid");
    expect(html).not.toContain('role="alert"');
  });
});

describe("MessageLine", () => {
  it("keeps the same room with and without an error", () => {
    const empty = renderToStaticMarkup(<MessageLine lines={2} />);
    const failed = renderToStaticMarkup(<MessageLine lines={2} error="No." />);
    expect(room(empty)).toBe("2.5rem");
    expect(room(failed)).toBe(room(empty));
  });

  it("shows the error in the place of the hint", () => {
    const html = renderToStaticMarkup(<MessageLine hint="A tip" error="No." />);
    expect(html).toContain("No.");
    expect(html).not.toContain("A tip");
  });
});
