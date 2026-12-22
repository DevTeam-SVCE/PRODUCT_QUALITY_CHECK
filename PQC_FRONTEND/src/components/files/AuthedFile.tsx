import React, { useEffect, useState } from 'react';
import { downloadInspectionFile, inspectionFileContentUrl } from '../../api/pqcApi';
import { getToken } from '../../api/session';

/**
 * Stored inspection files (GET /inspections/{id}/files/{file_id}/content). Without a login session the plain URL is
 * used exactly as before; with one, an <img> or a link cannot send the Authorization header, so the file is fetched
 * with it (pqcApi.downloadInspectionFile) and shown / saved from an object URL. Tokens never go into URLs.
 */
export function useInspectionFileUrl(inspectionId: string, fileId: string): string | null {
  const plain = inspectionFileContentUrl(inspectionId, fileId);
  const [url, setUrl] = useState<string | null>(() => (getToken() ? null : plain));
  useEffect(() => {
    if (!getToken()) {
      setUrl(plain);
      return undefined;
    }
    const controller = new AbortController();
    let objectUrl: string | null = null;
    setUrl(null);
    downloadInspectionFile(inspectionId, fileId, controller.signal)
      .then((blob) => {
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch(() => setUrl(null));
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [inspectionId, fileId, plain]);
  return url;
}

export const AuthedImage: React.FC<{ inspectionId: string; fileId: string; alt: string; className?: string }> = ({
  inspectionId,
  fileId,
  alt,
  className,
}) => {
  const url = useInspectionFileUrl(inspectionId, fileId);
  if (!url) return <div className="p-6 text-center text-xs text-[#8495A5]">Loading image…</div>;
  return <img src={url} alt={alt} className={className} />;
};

export interface AuthedFileLinkProps extends React.AnchorHTMLAttributes<HTMLAnchorElement> {
  inspectionId: string;
  fileId: string;
  /** File name to save under when downloading with a session. */
  fileName?: string | null;
}

export const AuthedFileLink: React.FC<AuthedFileLinkProps> = ({
  inspectionId,
  fileId,
  fileName,
  children,
  onClick,
  ...rest
}) => {
  const href = inspectionFileContentUrl(inspectionId, fileId);
  const handleClick = async (e: React.MouseEvent<HTMLAnchorElement>) => {
    onClick?.(e);
    if (e.defaultPrevented || !getToken()) return; // no session: the plain link works as it always did
    e.preventDefault();
    try {
      const blob = await downloadInspectionFile(inspectionId, fileId);
      const url = URL.createObjectURL(blob);
      if (rest.target === '_blank') {
        window.open(url, '_blank', 'noopener');
      } else {
        const a = document.createElement('a');
        a.href = url;
        a.download = fileName || 'download';
        a.click();
      }
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      window.alert(err instanceof Error ? err.message : String(err));
    }
  };
  return (
    <a href={href} onClick={handleClick} {...rest}>
      {children}
    </a>
  );
};
