import React, { useEffect, useRef, useState } from "react";
import * as pdfjsLib from "pdfjs-dist";
import { ChevronLeft, ChevronRight, Maximize2, Minimize2, Search, ZoomIn, ZoomOut } from "lucide-react";
import { Button, Input } from "@/components/ui/Primitives";

pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url
).toString();

export const PdfViewer: React.FC<{
  blob: Blob;
  initialPage?: number;
}> = ({ blob, initialPage = 1 }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [pdfDoc, setPdfDoc] = useState<pdfjsLib.PDFDocumentProxy | null>(null);
  const [pageNumber, setPageNumber] = useState(initialPage);
  const [numPages, setNumPages] = useState(1);
  const [scale, setScale] = useState(1.2);
  const [searchText, setSearchText] = useState("");
  const [pageMatchText, setPageMatchText] = useState<string | null>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const buf = await blob.arrayBuffer();
      const doc = await pdfjsLib.getDocument({ data: buf }).promise;
      if (!cancelled) {
        setPdfDoc(doc);
        setNumPages(doc.numPages);
        setPageNumber(Math.min(Math.max(initialPage, 1), doc.numPages));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [blob, initialPage]);

  useEffect(() => {
    if (!pdfDoc || !canvasRef.current) return;
    let cancelled = false;
    (async () => {
      const page = await pdfDoc.getPage(pageNumber);
      const viewport = page.getViewport({ scale });
      const canvas = canvasRef.current;
      if (!canvas || cancelled) return;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      canvas.height = viewport.height;
      canvas.width = viewport.width;
      await page.render({ canvasContext: ctx, viewport }).promise;

      if (searchText.trim()) {
        const textContent = await page.getTextContent();
        const combined = textContent.items
          .map((item) => ("str" in item ? item.str : ""))
          .join(" ");
        const idx = combined.toLowerCase().indexOf(searchText.trim().toLowerCase());
        setPageMatchText(idx >= 0 ? combined.slice(Math.max(0, idx - 60), idx + 140) : null);
      } else {
        setPageMatchText(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [pdfDoc, pageNumber, scale, searchText]);

  const toggleFullscreen = async () => {
    if (!containerRef.current) return;
    if (!document.fullscreenElement) {
      await containerRef.current.requestFullscreen();
      setIsFullscreen(true);
    } else {
      await document.exitFullscreen();
      setIsFullscreen(false);
    }
  };

  return (
    <div ref={containerRef} className="flex flex-col rounded-lg border border-zinc-200 bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-950">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-200 bg-white px-3 py-2 dark:border-zinc-800 dark:bg-zinc-900">
        <div className="flex items-center gap-1.5">
          <Button
            size="sm"
            variant="secondary"
            disabled={pageNumber <= 1}
            onClick={() => setPageNumber((p) => Math.max(1, p - 1))}
          >
            <ChevronLeft className="h-4 w-4" />
          </Button>
          <span className="px-2 text-xs font-medium">
            Page {pageNumber} / {numPages}
          </span>
          <Button
            size="sm"
            variant="secondary"
            disabled={pageNumber >= numPages}
            onClick={() => setPageNumber((p) => Math.min(numPages, p + 1))}
          >
            <ChevronRight className="h-4 w-4" />
          </Button>
        </div>

        <div className="flex items-center gap-1.5">
          <div className="relative w-48">
            <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-zinc-400" />
            <Input
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="Find in page..."
              className="h-8 pl-8 text-xs"
            />
          </div>
          <Button size="sm" variant="secondary" onClick={() => setScale((s) => Math.max(0.6, s - 0.2))}>
            <ZoomOut className="h-3.5 w-3.5" />
          </Button>
          <span className="text-xs font-mono">{Math.round(scale * 100)}%</span>
          <Button size="sm" variant="secondary" onClick={() => setScale((s) => Math.min(2.4, s + 0.2))}>
            <ZoomIn className="h-3.5 w-3.5" />
          </Button>
          <Button size="sm" variant="secondary" onClick={toggleFullscreen}>
            {isFullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
          </Button>
        </div>
      </div>

      {pageMatchText ? (
        <div className="border-b border-teal-200 bg-teal-50 px-3 py-1.5 text-xs text-teal-800 dark:border-teal-900 dark:bg-teal-950/50 dark:text-teal-200">
          Match on page {pageNumber}: &hellip;{pageMatchText}&hellip;
        </div>
      ) : null}

      <div className="ragdi-scroll flex max-h-[75vh] justify-center overflow-auto p-4">
        <canvas ref={canvasRef} className="rounded border border-zinc-200 shadow-sm dark:border-zinc-800" />
      </div>
    </div>
  );
};
