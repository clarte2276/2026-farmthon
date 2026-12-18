import React from "react";
import { Calendar, ExternalLink, MapPin } from "lucide-react";
import type { LocalProgram } from "../../api/planable";

interface LocalProgramListProps {
  programs?: LocalProgram[];
  regionLabel?: string;
}

export const LocalProgramList: React.FC<LocalProgramListProps> = ({ programs = [], regionLabel }) => {
  if (programs.length === 0) {
    return (
      <div className="mt-2.5 rounded-xl border border-line bg-canvas p-3 text-[11px] text-muted">
        {regionLabel ? `${regionLabel}에서` : "선택하신 지역에서"} 현재 바로 신청할 수 있는 등록 프로그램이 아직 없어요.
      </div>
    );
  }

  return (
    <div className="mt-2.5 space-y-2">
      {programs.map((prog, idx) => (
        <div
          key={`${prog.apply_url}-${idx}`}
          className="rounded-xl border border-line bg-white p-3 text-[11px] shadow-2xs"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="font-extrabold text-ink leading-snug">{prog.title}</div>
            <div className="flex items-center gap-1 shrink-0">
              <span
                className={`px-1.5 py-0.5 rounded-md text-[10px] font-bold border ${
                  prog.status === "접수중"
                    ? "bg-mint text-trust border-trust/25"
                    : "bg-canvas text-muted border-line"
                }`}
              >
                {prog.status}
              </span>
              <span className="px-1.5 py-0.5 rounded-md text-[10px] font-bold bg-peach text-pri border border-acc/30">
                {prog.fee}
              </span>
            </div>
          </div>

          <div className="mt-1.5 space-y-0.5 text-muted">
            <div className="flex items-center gap-1">
              <MapPin className="w-3 h-3 shrink-0 text-trust" />
              <span>
                <strong className="text-ink/85">{prog.org}</strong> · {prog.place}
              </span>
            </div>
            {prog.schedule && (
              <div className="flex items-center gap-1">
                <Calendar className="w-3 h-3 shrink-0 text-pri" />
                <span>{prog.schedule}</span>
              </div>
            )}
          </div>

          <div className="mt-2 pt-1.5 border-t border-line/70 flex justify-end">
            <a
              href={prog.apply_url}
              target="_blank"
              rel="noopener noreferrer"
              onClick={(e) => e.stopPropagation()}
              className="inline-flex items-center gap-1 text-[11px] font-extrabold text-trust underline underline-offset-2"
            >
              신청 페이지 열기 <ExternalLink className="w-3 h-3" />
            </a>
          </div>
        </div>
      ))}
    </div>
  );
};

export const ProgramApplyLinks: React.FC<{ programs?: LocalProgram[] }> = ({ programs = [] }) => {
  if (programs.length === 0) return null;
  return (
    <ul className="mt-1.5 space-y-1 pl-2 border-l-2 border-trust/30 text-[11px]">
      {programs.map((prog, idx) => (
        <li key={`${prog.apply_url}-${idx}`} className="text-ink/85 leading-snug">
          <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
            <a
              href={prog.apply_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-0.5 font-bold text-trust underline underline-offset-2"
            >
              <span>{prog.title}</span>
              <ExternalLink className="w-3 h-3 shrink-0 no-print" />
            </a>
            <span className="text-[10px] text-muted">
              ({prog.org} · {prog.fee} · {prog.status})
            </span>
          </div>
          <div className="hidden print:block text-[9px] text-muted break-all">{prog.apply_url}</div>
        </li>
      ))}
    </ul>
  );
};
