import { TriangleAlert } from 'lucide-react';
import { Button, Modal } from './index';

export function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel = 'Подтвердить',
  loading = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  message: string;
  confirmLabel?: string;
  loading?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  if (!open) return null;
  return (
    <Modal title={title} onClose={onCancel} width="max-w-sm" footer={<><Button variant="ghost" onClick={onCancel}>Отмена</Button><Button variant="danger" disabled={loading} onClick={onConfirm}>{loading ? 'Удаление…' : confirmLabel}</Button></>}>
      <p className="flex gap-3 text-sm text-muted"><TriangleAlert className="text-danger" />{message}</p>
    </Modal>
  );
}

