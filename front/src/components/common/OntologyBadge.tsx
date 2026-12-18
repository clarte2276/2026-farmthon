import React from "react";

interface OntologyBadgeProps {
  label: string;
}

export const OntologyBadge: React.FC<OntologyBadgeProps> = ({ label }) => {
  let cls = "bg-canvas text-ink border-line";

  if (label.includes("R1") || label.includes("R2") || label.includes("R5") || label.includes("R8") || label.includes("0원")) {
    cls = "bg-mint text-trust border-trust/25";
  } else if (label.includes("R6") || label.includes("R7") || label.includes("사전승인") || label.includes("사각지대")) {
    cls = "bg-dangerBg text-danger border-danger/25";
  } else if (label.includes("R4") || label.includes("R3") || label.includes("검수")) {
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
