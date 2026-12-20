/** Link para o endpoint na referência do Scalar (/api/reference). Serve no servidor e no cliente. */
export function scalarHref(tag: string, method: string, path: string) {
  return `/api/reference#tag/${encodeURIComponent(tag)}/${method.toUpperCase()}${path}`;
}
