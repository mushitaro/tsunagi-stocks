import { cn } from "@/lib/cn";

/** Structural loading skeleton (baseline-ui). */
export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded bg-white/10", className)} />;
}

export function CardSkeleton() {
  return (
    <div className="card p-4 space-y-3" aria-busy="true" aria-live="polite">
      <Skeleton className="h-5 w-24" />
      <div className="grid grid-cols-2 gap-3">
        <Skeleton className="h-10" />
        <Skeleton className="h-10" />
        <Skeleton className="h-10" />
        <Skeleton className="h-10" />
      </div>
      <Skeleton className="h-32" />
    </div>
  );
}
