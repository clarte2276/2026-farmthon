type Pose = "hi" | "guide" | "think" | "idea" | "cheer" | "fight";

const asset = (name: string) => `${import.meta.env.BASE_URL}ontori/${name}.webp`;

export function Ontori({ pose, className = "" }: { pose: Pose; className?: string }) {
  return <img src={asset(pose)} alt="" decoding="async" className={`no-print object-contain ${className}`} />;
}

export function OntoriLoading({ variant = "load" }: { variant?: "load" | "jump" }) {
  const frames = variant === "jump" ? [1, 2, 3, 4, 5, 6] : [1, 2, 3, 4];
  const prefix = variant === "jump" ? "s" : "l";
  return (
    <div
      className={`${variant === "jump" ? "ontori-star-frames w-[96px]" : "ontori-frames w-[75px]"} no-print relative mb-3 h-32`}
      aria-hidden="true"
    >
      {frames.map((frame) => (
        <img key={frame} className="absolute inset-0 h-full w-full object-contain" src={asset(`${prefix}${frame}`)} alt="" />
      ))}
    </div>
  );
}
