import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ItemForm } from "../components/ItemForm";
import { Button, Card, ErrorState, Loading, Modal, Notice, StatusTag, useToast } from "../components/ui";
import { capitalize, config } from "../config";
import { api } from "../lib/api";
import { errorText, useLoad, useTitle } from "../lib/hooks";

export function ItemDetail() {
  const { id = "" } = useParams();
  const { data: item, error, retry, setData } = useLoad(() => api.getItem(id), id);
  useTitle(item?.name);
  const [open, setOpen] = useState<"edit" | "delete" | null>(null);
  const [busy, setBusy] = useState(false);
  const [deleteError, setDeleteError] = useState<string>();
  const navigate = useNavigate();
  const toast = useToast();
  const close = () => setOpen(null);

  async function remove() {
    setBusy(true);
    setDeleteError(undefined);
    try {
      await api.deleteItem(id);
      toast(`${item?.name} deleted`);
      navigate("/app/items", { replace: true });
    } catch (err) {
      setDeleteError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <>
      <p><Link to="/app/items" className="text-link">All {config.item.many}</Link></p>
      {!item && <h1 className="sr-only">{capitalize(config.item.one)}</h1>}
      {error && <ErrorState message={error} onRetry={retry} />}
      {!item && !error && <Loading rows={2} />}
      {item && (
        <>
          <div className="row spread">
            <h1>{item.name}</h1>
            <StatusTag status={item.status} />
          </div>
          <Card className="stack detail">
            <dl className="facts">
              <div><dt>Category</dt><dd>{item.category}</dd></div>
              <div>
                <dt>Last updated</dt>
                <dd>{new Date(item.updatedAt).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</dd>
              </div>
            </dl>
            <div>
              <h2>Notes</h2>
              <p className="prose">{item.description || "No notes yet."}</p>
            </div>
          </Card>
          <div className="row">
            <Button onClick={() => setOpen("edit")}>Edit</Button>
            <Button variant="red" onClick={() => { setDeleteError(undefined); setOpen("delete"); }}>Delete</Button>
          </div>

          <Modal open={open === "edit"} title={`Edit ${config.item.one}`} onClose={close}>
            <ItemForm
              item={item}
              onCancel={close}
              onSave={async (input) => {
                setData(await api.updateItem(id, input));
                close();
                toast("Changes saved");
              }}
            />
          </Modal>
          <Modal open={open === "delete"} title={`Delete ${item.name}?`} onClose={close}>
            <div className="stack">
              {deleteError && <Notice color="red">{deleteError}</Notice>}
              <p>This can't be undone.</p>
              <div className="row">
                <Button variant="red" busy={busy} onClick={remove}>Delete</Button>
                <Button variant="white" onClick={close}>Keep it</Button>
              </div>
            </div>
          </Modal>
        </>
      )}
    </>
  );
}
