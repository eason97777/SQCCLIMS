import { useEffect, useState, type ReactNode } from "react";
import { apiClient, getAuthToken } from "../../api/apiClient";

// Only local file routes may receive the stored bearer token.
function filePath(path: string) {
  try {
    const url = new URL(path, window.location.origin);
    if (url.origin === window.location.origin &&
        /^\/api\/(outputs\/|characterization-files\/\d+\/(preview|download)$)/.test(url.pathname)) {
      return url.pathname + url.search;
    }
  } catch {
    return "";
  }
  return "";
}

function BlobPreview({ path, pdf, alt, className, loading }: {
  path: string; pdf?: boolean; alt: string; className?: string; loading?: "lazy";
}) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    let objectUrl = "";
    apiClient.getBlob(path).then(blob => {
      if (!active) return;
      // Keep an uploaded file with a misleading MIME type out of an HTML browsing context.
      objectUrl = URL.createObjectURL(pdf ? blob.slice(0, blob.size, "application/pdf") : blob);
      setUrl(objectUrl);
    }).catch(err => { if (active) setError(err instanceof Error ? err.message : "文件读取失败"); });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [path, pdf]);
  if (error) return <span role="alert">{error}</span>;
  if (!url) return <span>载入中…</span>;
  return pdf ? <iframe className={className} title={alt} src={url} />
    : <img className={className} src={url} alt={alt} loading={loading} />;
}

export function FilePreview({ src, pdf, alt, className, loading }: {
  src: string; pdf?: boolean; alt: string; className?: string; loading?: "lazy";
}) {
  const path = filePath(src);
  if (!path) return <span>文件地址无效</span>;
  if (getAuthToken()) return <BlobPreview key={path} {...{path, pdf, alt, className, loading}} />;
  return pdf ? <iframe className={className} title={alt} src={path} />
    : <img className={className} src={path} alt={alt} loading={loading} />;
}

export function FileLink({ href, download, children, className }: {
  href: string; download?: string; children: ReactNode; className?: string;
}) {
  const [error, setError] = useState("");
  const path = filePath(href);
  if (!path) return <span>文件地址无效</span>;
  if (!getAuthToken()) {
    return <a href={path} className={className} download={download}
      target={download ? undefined : "_blank"} rel="noreferrer">{children}</a>;
  }
  async function open() {
    setError("");
    let tab: Window | null = null;
    try {
      if (download) return await apiClient.downloadFile(path, download);
      // Open from the user gesture. Wait for an authenticated response before navigating.
      tab = window.open("about:blank", "_blank");
      if (!tab) throw new Error("请允许本机网站打开新标签页。");
      tab.opener = null;
      const blob = await apiClient.getBlob(path);
      if (tab.closed) return;
      const safe = /^(image\/(png|jpeg|webp)|application\/json|text\/plain)\b/.test(blob.type)
        ? blob : blob.slice(0, blob.size, "text/plain;charset=utf-8");
      const url = URL.createObjectURL(safe);
      window.setTimeout(() => URL.revokeObjectURL(url), 60000);
      tab.location.replace(url);
    } catch (err) {
      tab?.close();
      setError(err instanceof Error ? err.message : "文件读取失败");
    }
  }
  return <>
    <button type="button" className={className || "ghost-button"} onClick={() => void open()}>{children}</button>
    {error && <span role="alert">{error}</span>}
  </>;
}
