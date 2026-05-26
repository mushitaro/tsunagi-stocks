import { Dialog as BaseDialog } from "@base-ui-components/react/dialog";
import { type ReactNode } from "react";

import { cn } from "@/lib/cn";

type Props = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  className?: string;
};

/** Modal Dialog primitive (baseline-ui: use Base UI for keyboard/focus). */
export function Dialog({ open, onOpenChange, title, description, children, className }: Props) {
  return (
    <BaseDialog.Root open={open} onOpenChange={onOpenChange}>
      <BaseDialog.Portal>
        <BaseDialog.Backdrop className="fixed inset-0 z-modal bg-black/60 transition-opacity duration-150 data-[ending-style]:opacity-0 data-[starting-style]:opacity-0" />
        <BaseDialog.Popup
          className={cn(
            "fixed left-1/2 top-1/2 z-modal -translate-x-1/2 -translate-y-1/2",
            "w-[min(92vw,460px)] card p-5 space-y-4",
            "transition-opacity duration-150",
            "data-[ending-style]:opacity-0 data-[starting-style]:opacity-0",
            className,
          )}
        >
          <BaseDialog.Title className="text-lg font-semibold text-balance">{title}</BaseDialog.Title>
          {description && (
            <BaseDialog.Description className="text-xs text-slate-400 text-pretty">
              {description}
            </BaseDialog.Description>
          )}
          {children}
        </BaseDialog.Popup>
      </BaseDialog.Portal>
    </BaseDialog.Root>
  );
}
