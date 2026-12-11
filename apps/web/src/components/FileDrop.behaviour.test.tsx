// @vitest-environment jsdom
import { act } from "react";
import { hydrateRoot, type Root } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FileDrop } from "./FileDrop";

const FILE = new File(["x"], "base.docx");
const onFiles = vi.fn();

let container: HTMLDivElement;
let root: Root;

const page = (
  <FileDrop
    buttonLabel="Choose file"
    accept=".docx"
    busy={false}
    onFiles={onFiles}
  >
    Drop the file here, or
  </FileDrop>
);

beforeEach(() => {
  (
    globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  ).IS_REACT_ACT_ENVIRONMENT = true;
  onFiles.mockReset();
  container = document.createElement("div");
  container.innerHTML = renderToString(page); // what the server sends
  document.body.append(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

it("takes a file chosen before the page's script was ready", () => {
  // jsdom cannot fill a file input itself.
  Object.defineProperty(container.querySelector("input")!, "files", {
    value: [FILE],
  });

  act(() => {
    root = hydrateRoot(container, page);
  });

  expect(onFiles).toHaveBeenCalledExactlyOnceWith([FILE]);
});

it("passes nothing on when no file was chosen", () => {
  act(() => {
    root = hydrateRoot(container, page);
  });

  expect(onFiles).not.toHaveBeenCalled();
});
