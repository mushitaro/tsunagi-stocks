import { type ReactNode } from "react";

import { TopNav } from "@/components/TopNav";

/**
 * Shell wraps every route below the TopNav.
 * Keeps the navigation persistent so global controls (Pause-All / Shutdown
 * / section switcher) are always one click away.
 */
export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh flex flex-col">
      <TopNav />
      <div className="flex-1 flex flex-col">{children}</div>
    </div>
  );
}
