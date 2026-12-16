import { useEffect, useState } from "react";
import { useStorageBuckets, useStorageObjects, type StorageEntry } from "@/lib/userManagerApi";
import { AppTable, type AppTableColumn } from "@/components/common/AppTable";

function formatSize(size: number | null): string {
  if (size == null) return "";
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  if (size < 1024 * 1024 * 1024) return `${(size / (1024 * 1024)).toFixed(1)} MB`;
  return `${(size / (1024 * 1024 * 1024)).toFixed(1)} GB`;
}

function formatWhen(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

function errorText(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
  return detail || fallback;
}

export default function StorageSection() {
  const bucketsQuery = useStorageBuckets();
  const [bucket, setBucket] = useState("");
  const [prefix, setPrefix] = useState("");
  const available = bucketsQuery.data?.available ?? false;
  const objectsQuery = useStorageObjects(bucket, prefix, available);

  useEffect(() => {
    const names = bucketsQuery.data?.buckets ?? [];
    if (!bucket && names.length > 0) setBucket(names[0]);
  }, [bucket, bucketsQuery.data]);

  const crumbs = prefix.split("/").filter(Boolean);

  const openFolder = (next: string) => setPrefix(next);

  const columns: AppTableColumn<StorageEntry>[] = [
    {
      key: "name",
      header: "Name",
      render: (row) => row.kind === "folder"
        ? <button type="button" className="btn btn-outline" onClick={() => openFolder(row.prefix)}>{row.name}</button>
        : row.name,
    },
    {
      key: "kind",
      header: "Type",
      width: 110,
      render: (row) => row.kind === "folder" ? "Folder" : "File",
    },
    {
      key: "size",
      header: "Size",
      width: 120,
      align: "right",
      render: (row) => row.kind === "file" ? formatSize(row.size) : "",
    },
    {
      key: "modified",
      header: "Last modified",
      width: 220,
      render: (row) => formatWhen(row.last_modified),
    },
  ];

  if (bucketsQuery.isLoading) {
    return <p className="page-subtitle">Loading storage…</p>;
  }
  if (bucketsQuery.isError) {
    return <p className="page-subtitle">{errorText(bucketsQuery.error, "The object store could not be reached.")}</p>;
  }
  if (!available) {
    return <p className="page-subtitle">{bucketsQuery.data?.reason || "This deployment does not use the S3 object store."}</p>;
  }

  const buckets = bucketsQuery.data?.buckets ?? [];

  return (
    <div>
      {buckets.length === 0 ? (
        <p className="page-subtitle">This store has no buckets.</p>
      ) : (
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 16 }}>
          {buckets.map((name) => (
            <button
              key={name}
              type="button"
              className={name === bucket ? "btn btn-primary" : "btn btn-outline"}
              onClick={() => {
                setBucket(name);
                setPrefix("");
              }}
            >
              {name}
            </button>
          ))}
        </div>
      )}

      {bucket && (
        <>
          <div style={{ display: "flex", gap: 6, alignItems: "center", marginBottom: 12, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-outline" onClick={() => setPrefix("")}>/</button>
            {crumbs.map((part, index) => {
              const next = crumbs.slice(0, index + 1).join("/") + "/";
              return (
                <button key={next} type="button" className="btn btn-outline" onClick={() => setPrefix(next)}>
                  {part}
                </button>
              );
            })}
          </div>
          {objectsQuery.isError ? (
            <p className="page-subtitle">{errorText(objectsQuery.error, "That folder could not be listed.")}</p>
          ) : (
            <>
              <AppTable
                columns={columns}
                rows={objectsQuery.data?.entries ?? []}
                rowKey={(row) => row.kind === "folder" ? row.prefix : row.key}
                isLoading={objectsQuery.isLoading}
                emptyText="This folder is empty."
              />
              {objectsQuery.data?.truncated && (
                <p className="page-subtitle" style={{ marginTop: 12 }}>Showing the first 1000 entries.</p>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
