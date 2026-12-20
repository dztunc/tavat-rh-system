import { NextResponse, type NextRequest } from "next/server";

// Um único Next.js atende os domínios:
//   app.tavat.com.br   -> telas do app (pasta src/app/app); /docs também, para o chat usar a sessão do app
//   docs.tavat.com.br  -> documentação (pasta src/app/docs)
//   demais hosts       -> landing page (public/landing.html); /docs também abre a documentação
const APP_URL = process.env.APP_URL ?? "http://app.localhost:8090";

function docs(req: NextRequest, pathname: string) {
  // /docs/x/y.md -> versão em markdown da página
  const md = pathname.match(/^\/docs\/(.+)\.md$/);
  if (md) {
    const url = req.nextUrl.clone();
    url.pathname = `/docs/md/${md[1]}`;
    return NextResponse.rewrite(url);
  }
  return NextResponse.next();
}

export function proxy(req: NextRequest) {
  const host = (req.headers.get("x-forwarded-host") ?? req.headers.get("host") ?? "").toLowerCase();
  const { pathname } = req.nextUrl;

  if (host.startsWith("docs.")) {
    if (pathname === "/docs" || pathname.startsWith("/docs/")) return docs(req, pathname);
    const url = req.nextUrl.clone();
    url.pathname = pathname.endsWith(".md")
      ? `/docs/md${pathname.replace(/\.md$/, "")}`
      : `/docs${pathname === "/" ? "" : pathname}`;
    return NextResponse.rewrite(url);
  }

  if (pathname === "/docs" || pathname.startsWith("/docs/")) return docs(req, pathname);

  if (host.startsWith("app.")) {
    if (pathname.startsWith("/app")) return NextResponse.next();
    const url = req.nextUrl.clone();
    url.pathname = `/app${pathname === "/" ? "" : pathname}`;
    return NextResponse.rewrite(url);
  }

  if (pathname === "/llms.txt") return NextResponse.rewrite(new URL("/docs/llms.txt", req.url));
  if (pathname === "/entrar") return NextResponse.redirect(`${APP_URL}/login`);
  // telas de conta e páginas legais ficam no app (lá a /api responde)
  if (["/primeiro-acesso", "/esqueci-senha", "/termos", "/privacidade"].includes(pathname))
    return NextResponse.redirect(`${APP_URL}${pathname}`);
  if (pathname === "/") {
    const url = req.nextUrl.clone();
    url.pathname = "/landing.html";
    return NextResponse.rewrite(url);
  }
  if (pathname.startsWith("/app")) return NextResponse.redirect(`${APP_URL}/login`);
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next/|api/|assets/|icons/|favicon|manifest|sw\\.js|landing\\.html).*)"],
};
