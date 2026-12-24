import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { ItemForm } from "../components/ItemForm";
import { Button, EmptyState, ErrorState, Field, Loading, Modal, StatusTag, useToast } from "../components/ui";
import { capitalize, config } from "../config";
import { api } from "../lib/api";
import { useLoad, useTitle } from "../lib/hooks";
import { STATUSES, STATUS_LABEL, type Status } from "../lib/types";

export function Items() {
  const many = capitalize(config.item.many);
  useTitle(many);
  const { data, error, retry } = useLoad(api.listItems);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<Status | "all">("all");
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();

  const adding = params.get("new") === "1";
  const setAdding = (on: boolean) =>
    setParams((p) => {
      if (on) p.set("new", "1");
      else p.delete("new");
      return p;
    }, { replace: true });

  const shown = data?.filter(
    (i) => (status === "all" || i.status === status) && i.name.toLowerCase().includes(query.trim().toLowerCase()),
  );

  return (
    <>
      <div className="row spread">
        <h1>{many}</h1>
        <Button onClick={() => setAdding(true)}>Add {config.item.one}</Button>
      </div>

      {error && <ErrorState message={error} onRetry={retry} />}
      {!data && !error && <Loading rows={4} />}
      {data?.length === 0 && (
        <EmptyState title={`No ${config.item.many} yet`} text={`Use the "Add ${config.item.one}" button to create the first one.`} />
      )}

      {shown && data && data.length > 0 && (
        <>
          <div className="filters">
            <Field label="Search by name">
              {(p) => <input {...p} type="search" value={query} onChange={(e) => setQuery(e.target.value)} />}
            </Field>
            <Field label="Status">
              {(p) => (
                <select {...p} value={status} onChange={(e) => setStatus(e.target.value as Status | "all")}>
                  <option value="all">All</option>
                  {STATUSES.map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
                </select>
              )}
            </Field>
          </div>
          <p role="status">{shown.length} of {data.length} {config.item.many}</p>
          {shown.length === 0 ? (
            <EmptyState title="No matches" text="Try a different name or status.">
              <Button variant="white" onClick={() => { setQuery(""); setStatus("all"); }}>Clear filters</Button>
            </EmptyState>
          ) : (
            <ul className="items">
              {shown.map((item) => (
                <li key={item.id}>
                  <Link to={`/app/items/${item.id}`} className="item">
                    <span className="item-name">{item.name}</span>
                    <span>{item.category}</span>
                    <StatusTag status={item.status} />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      <Modal open={adding} title={`Add ${config.item.one}`} onClose={() => setAdding(false)}>
        <ItemForm
          onCancel={() => setAdding(false)}
          onSave={async (input) => {
            const item = await api.createItem(input);
            toast(`${item.name} added`);
            navigate(`/app/items/${item.id}`);
          }}
        />
      </Modal>
    </>
  );
}
