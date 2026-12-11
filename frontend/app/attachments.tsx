"use client";

import { FileText, Image, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type ChangeEvent, type ReactNode } from "react";

export type Attachment = { id: string; file: File };

function AttachmentPreview({ file }: { file: File }) {
  const [preview, setPreview] = useState("");

  useEffect(() => {
    if (!/^image\/(?:avif|gif|jpe?g|png|webp|bmp)$/i.test(file.type)) return;
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  return <span className="attachment-preview" aria-hidden="true">
    {preview
      // The local object URL is released when the preview leaves the composer.
      // eslint-disable-next-line @next/next/no-img-element
      ? <img src={preview} alt="" draggable={false} onError={() => setPreview("")} />
      : <FileText size={17} />}
  </span>;
}

export function AttachmentPicker({ files, onAdd, onRemove, children }: {
  files: Attachment[];
  onAdd: (files: File[]) => void;
  onRemove: (id: string) => void;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const firstOption = useRef<HTMLButtonElement>(null);
  const photos = useRef<HTMLInputElement>(null);
  const documents = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    firstOption.current?.focus();
    function dismiss(event: PointerEvent) {
      if (event.target instanceof Node && !box.current?.contains(event.target)) setOpen(false);
    }
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [open]);

  function choose(input: HTMLInputElement | null) {
    trigger.current?.focus();
    setOpen(false);
    input?.click();
  }

  function picked(event: ChangeEvent<HTMLInputElement>) {
    const selection = Array.from(event.currentTarget.files ?? []);
    event.currentTarget.value = "";
    if (selection.length) onAdd(selection);
  }

  return <div className="attachment-picker" ref={box} onBlur={event => {
    if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false);
  }} onKeyDown={event => {
    if (event.key === "Escape" && open) {
      event.preventDefault();
      event.stopPropagation();
      trigger.current?.focus();
      setOpen(false);
    }
  }}>
    <button ref={trigger} className="composer-add" type="button" aria-label="Добавить вложения"
      aria-expanded={open} aria-controls={id} onClick={() => setOpen(value => !value)}>{children}</button>
    <input type="file" ref={photos} accept="image/*" multiple hidden onChange={picked} />
    <input type="file" ref={documents} multiple hidden onChange={picked} />
    <div className="attachment-extras">
      {files.length > 0 && <div className="attachment-tray">
        <ul className="attachment-list" aria-label="Вложения в черновике">
          {files.map(({ id, file }) => <li className="attachment-chip" key={id}>
            <AttachmentPreview file={file} />
            <span className="attachment-name" dir="auto" title={file.name}>{file.name}</span>
            <button type="button" aria-label={`Убрать ${file.name}`} onClick={() => {
              trigger.current?.focus();
              onRemove(id);
            }}><X size={14} /></button>
          </li>)}
        </ul>
        <p>Пока отправляется только текст</p>
      </div>}
      <div id={id} className="attachment-options" hidden={!open}>
        <button ref={firstOption} type="button" onClick={() => choose(photos.current)}><Image size={17} aria-hidden="true" /> Фото</button>
        <button type="button" onClick={() => choose(documents.current)}><FileText size={17} aria-hidden="true" /> Файлы</button>
      </div>
    </div>
  </div>;
}
