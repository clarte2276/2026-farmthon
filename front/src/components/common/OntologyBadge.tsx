import React from "react";

interface OntologyBadgeProps {
  label: string;
}

export const OntologyBadge: React.FC<OntologyBadgeProps> = ({ label }) => {
  let cls = "bg-canvas text-ink border-line";

  if (label.includes("시범") || label.includes("편의시설") || label.includes("0원")) {
    cls = "bg-mint text-trust border-trust/25";
  } else if (label.includes("승인") || label.includes("지원 없음")) {
    cls = "bg-dangerBg text-danger border-danger/25";
  } else if (label.includes("이동 도움") || label.includes("검수")) {
    cls = "bg-amber-50 text-amber-800 border-amber-300";
  } else if (label.includes("이야기") || label.includes("관련")) {
    cls = "bg-peach text-pri border-acc/35";
  }

  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-bold border ${cls}`}>
      {label}
    </span>
  );
};
