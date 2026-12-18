import React from "react";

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
  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 bg-black/45 flex items-center justify-center p-4"
      onClick={onCancel}
    >
      <div
        className="w-full max-w-[380px] bg-white rounded-2xl p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 className="text-base font-extrabold text-ink">{title}</h2>
        <p className="text-xs text-muted mt-2 leading-relaxed">{description}</p>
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
    </div>
  );
};
