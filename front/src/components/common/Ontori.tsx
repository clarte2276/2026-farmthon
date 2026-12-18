type Pose = "hi" | "guide" | "think" | "idea" | "cheer" | "fight";

const asset = (name: string) => `${import.meta.env.BASE_URL}ontori/${name}.webp`;

export function Ontori({ pose, className = "" }: { pose: Pose; className?: string }) {
  return <img src={asset(pose)} alt="" decoding="async" className={`no-print object-contain ${className}`} />;
}

export function OntoriLoading() {
  return (
    <div className="ontori-frames no-print relative mb-3 h-32 w-[75px]" aria-hidden="true">
      {[1, 2, 3, 4].map((frame) => (
        <img key={frame} className="absolute inset-0 h-full w-full object-contain" src={asset(`l${frame}`)} alt="" />
      ))}
    </div>
  );
}
