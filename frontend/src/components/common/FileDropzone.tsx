import React, { useRef, useState } from "react";
import { UploadCloud } from "lucide-react";

export function FileDropzone({
  selectedFile,
  onFileSelected,
  accept = ".csv,.json",
}: {
  selectedFile: File | null;
  onFileSelected: (file: File) => void;
  accept?: string;
}) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) onFileSelected(file);
  };

  return (
    <div
      className="dropzone"
      style={dragging ? { borderColor: "var(--accent-primary)", background: "var(--accent-soft)" } : undefined}
      onClick={() => inputRef.current?.click()}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
    >
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        style={{ display: "none" }}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onFileSelected(f);
        }}
      />
      <UploadCloud size={26} color="var(--accent-primary)" />
      <div style={{ marginTop: 8, fontWeight: 600 }}>
        {selectedFile ? selectedFile.name : "Drop a CSV or JSON file here, or click to browse"}
      </div>
      <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4 }}>
        Rows failing contract checks are safely routed to Quarantine.
      </div>
    </div>
  );
}
