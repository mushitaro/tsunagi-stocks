import { AlertDialog as BaseAlertDialog } from "@base-ui-components/react/alert-dialog";
import { type ReactNode } from "react";

import { cn } from "@/lib/cn";

type Props = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  onConfirm: () => void;
  destructive?: boolean;
};

/**
 * AlertDialog for destructive / irreversible actions (baseline-ui).
 * Uses Base UI primitive — keyboard, focus trap, Esc to close are built-in.
 */
export function AlertDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel = "確認",
  cancelLabel = "キャンセル",
  onConfirm,
  destructive,
}: Props) {
  return (
    <BaseAlertDialog.Root open={open} onOpenChange={onOpenChange}>
      <BaseAlertDialog.Portal>
        <BaseAlertDialog.Backdrop className="fixed inset-0 z-modal bg-black/60 transition-opacity duration-150 data-[ending-style]:opacity-0 data-[starting-style]:opacity-0" />
        <BaseAlertDialog.Popup
          className={cn(
            "fixed left-1/2 top-1/2 z-modal -translate-x-1/2 -translate-y-1/2",
            "w-[min(92vw,420px)] card p-5 space-y-4",
            "transition-opacity duration-150",
            "data-[ending-style]:opacity-0 data-[starting-style]:opacity-0",
          )}
        >
          <BaseAlertDialog.Title className="text-lg font-semibold text-balance">
            {title}
          </BaseAlertDialog.Title>
          <BaseAlertDialog.Description className="text-sm text-slate-300 text-pretty">
            {description}
          </BaseAlertDialog.Description>
          <div className="flex justify-end gap-2 pt-2">
            <BaseAlertDialog.Close className="px-3 py-1.5 rounded bg-white/10 hover:bg-white/15 text-sm">
              {cancelLabel}
            </BaseAlertDialog.Close>
            <BaseAlertDialog.Close
              onClick={onConfirm}
              className={cn(
                "px-3 py-1.5 rounded text-sm",
                destructive
                  ? "bg-accent-danger/20 text-accent-danger hover:bg-accent-danger/30"
                  : "bg-accent/20 text-accent hover:bg-accent/30",
              )}
            >
              {confirmLabel}
            </BaseAlertDialog.Close>
          </div>
        </BaseAlertDialog.Popup>
      </BaseAlertDialog.Portal>
    </BaseAlertDialog.Root>
  );
}
