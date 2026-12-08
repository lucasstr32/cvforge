/**
 * Sends the chosen template to the web app's upload route. Runs in the browser, so no
 * server-only code here. The answer is a result, never a thrown error.
 */
import { checkTemplateFile } from "./templates";

type Fetch = (url: string, init: RequestInit) => Promise<Response>;

export type UploadResult =
  { ok: true; id: string } | { ok: false; code: string | undefined };

export async function uploadTemplate(
  file: File,
  fetchImpl: Fetch = fetch,
): Promise<UploadResult> {
  const refused = checkTemplateFile(file);
  if (refused) return { ok: false, code: refused };
  const form = new FormData();
  form.append("file", file);
  try {
    const response = await fetchImpl("/api/templates", {
      method: "POST",
      body: form,
    });
    const body = await response.json().catch(() => undefined);
    if (response.status === 202 && typeof body?.id === "string") {
      return { ok: true, id: body.id };
    }
    return {
      ok: false,
      code: typeof body?.code === "string" ? body.code : undefined,
    };
  } catch {
    return { ok: false, code: undefined };
  }
}
