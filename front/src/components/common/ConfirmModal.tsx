import React, { useEffect, useRef } from "react";

interface ConfirmModalProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  loading?: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}

export const ConfirmModal: React.FC<ConfirmModalProps> = ({
  open,
  title,
  description,
  confirmLabel = "확정하기",
  loading = false,
  onCancel,
  onConfirm,
}) => {
  const dialogRef = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!open || !dialog) return;
    dialog.showModal();
    return () => dialog.close();
  }, [open]);

  if (!open) return null;

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="confirm-modal-title"
      aria-describedby="confirm-modal-description"
      className="w-[calc(100%_-_2rem)] max-w-[380px] rounded-2xl shadow-2xl backdrop:bg-black/45"
      onCancel={(e) => { e.preventDefault(); if (!loading) onCancel(); }}
      onClick={(e) => { if (e.target === e.currentTarget && !loading) onCancel(); }}
    >
      <div className="bg-white p-5">
        <h2 id="confirm-modal-title" className="text-base font-extrabold text-ink">{title}</h2>
        <p id="confirm-modal-description" className="text-xs text-muted mt-2 leading-relaxed">{description}</p>
        <div className="flex gap-2 mt-5">
          <button
            type="button"
            disabled={loading}
            onClick={onCancel}
            className="touch-btn flex-1 border border-line rounded-xl font-bold text-sm text-ink bg-white"
          >
            돌아가기
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={onConfirm}
            className="touch-btn flex-[1.5] rounded-xl font-bold text-sm text-white bg-pri disabled:opacity-50"
          >
            {loading ? "정리 중..." : confirmLabel}
          </button>
        </div>
      </div>
    </dialog>
  );
};
