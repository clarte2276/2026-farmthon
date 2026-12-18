import React, { useMemo, useState } from "react";

interface DateWheelModalProps {
  open: boolean;
  value: string; // YYYY-MM-DD
  onClose: () => void;
  onConfirm: (dateStr: string) => void;
}

export const DateWheelModal: React.FC<DateWheelModalProps> = ({
  open,
  value,
  onClose,
  onConfirm,
}) => {
  const currentYear = new Date().getFullYear();
  const parsed = useMemo(() => {
    if (value && /^\d{4}-\d{2}-\d{2}$/.test(value)) {
      const [y, m, d] = value.split("-").map(Number);
      return { y, m, d };
    }
    return { y: 1995, m: 1, d: 1 };
  }, [value]);

  const [year, setYear] = useState(parsed.y);
  const [month, setMonth] = useState(parsed.m);
  const [day, setDay] = useState(parsed.d);

  const years = useMemo(
    () => Array.from({ length: currentYear - 1925 + 1 }, (_, i) => currentYear - i),
    [currentYear],
  );
  const months = useMemo(() => Array.from({ length: 12 }, (_, i) => i + 1), []);
  const maxDay = useMemo(() => new Date(year, month, 0).getDate(), [year, month]);
  const days = useMemo(() => Array.from({ length: maxDay }, (_, i) => i + 1), [maxDay]);

  if (!open) return null;

  const safeDay = Math.min(day, maxDay);

  const handleConfirm = () => {
    const mm = String(month).padStart(2, "0");
    const dd = String(safeDay).padStart(2, "0");
    onConfirm(`${year}-${mm}-${dd}`);
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/45 flex items-end justify-center"
      onClick={onClose}
    >
      <div
        className="w-full max-w-[440px] bg-white rounded-t-2xl p-5 safe-bottom shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-base font-extrabold text-ink">생년월일을 선택해 주세요</h2>
          <span className="text-xs font-bold text-pri">
            {year}년 {month}월 {safeDay}일
          </span>
        </div>

        <div className="grid grid-cols-3 gap-2 my-3">
          {/* Year wheel */}
          <div>
            <div className="text-[11px] font-bold text-muted text-center mb-1">년</div>
            <div className="h-44 overflow-y-auto no-scrollbar border border-line rounded-xl bg-canvas p-1 space-y-1">
              {years.map((y) => (
                <button
                  key={y}
                  type="button"
                  onClick={() => setYear(y)}
                  className={`w-full py-2 rounded-lg text-sm font-semibold transition ${
                    y === year ? "bg-pri text-white font-extrabold" : "text-ink hover:bg-peach"
                  }`}
                >
                  {y}년
                </button>
              ))}
            </div>
          </div>

          {/* Month wheel */}
          <div>
            <div className="text-[11px] font-bold text-muted text-center mb-1">월</div>
            <div className="h-44 overflow-y-auto no-scrollbar border border-line rounded-xl bg-canvas p-1 space-y-1">
              {months.map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setMonth(m)}
                  className={`w-full py-2 rounded-lg text-sm font-semibold transition ${
                    m === month ? "bg-pri text-white font-extrabold" : "text-ink hover:bg-peach"
                  }`}
                >
                  {m}월
                </button>
              ))}
            </div>
          </div>

          {/* Day wheel */}
          <div>
            <div className="text-[11px] font-bold text-muted text-center mb-1">일</div>
            <div className="h-44 overflow-y-auto no-scrollbar border border-line rounded-xl bg-canvas p-1 space-y-1">
              {days.map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => setDay(d)}
                  className={`w-full py-2 rounded-lg text-sm font-semibold transition ${
                    d === safeDay ? "bg-pri text-white font-extrabold" : "text-ink hover:bg-peach"
                  }`}
                >
                  {d}일
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="flex gap-2 mt-4">
          <button
            type="button"
            onClick={onClose}
            className="touch-btn flex-1 border border-line rounded-xl font-bold text-sm text-ink bg-white"
          >
            취소
          </button>
          <button
            type="button"
            onClick={handleConfirm}
            className="touch-btn flex-[2] rounded-xl font-bold text-sm text-white bg-pri"
          >
            선택 완료
          </button>
        </div>
      </div>
    </div>
  );
};
