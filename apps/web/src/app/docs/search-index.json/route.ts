import { searchIndex } from "@/lib/docs/source";

export const dynamic = "force-static";

export function GET() {
  return Response.json(searchIndex());
}
