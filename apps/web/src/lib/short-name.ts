/** The text before the @, so the bar shows `pepe` for `pepe@example.com`. Other text is unchanged. */
export function shortName(text: string): string {
  const at = text.indexOf("@");
  return at > 0 ? text.slice(0, at) : text;
}
