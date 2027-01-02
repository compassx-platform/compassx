import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Camera, Trash2 } from 'lucide-react';
import { toProfilePhoto } from '@/lib/profilePhoto';
import { useUpdateMyPhoto } from '@/lib/userManagerApi';

const CHOICE_STYLE = {
  width: '100%',
  display: 'flex',
  alignItems: 'center',
  gap: 10,
  padding: '8px 10px',
  borderRadius: 6,
  border: 'none',
  background: 'transparent',
  cursor: 'pointer',
  textAlign: 'left',
  whiteSpace: 'nowrap',
  fontSize: '0.82rem',
} as const;

interface ProfilePhotoHeaderProps {
  photo?: string | null;
  initial: string;
  /** Shown beside the picture: the user's name and email. */
  children: ReactNode;
}

/** The user's picture in the profile menu. Clicking it adds, changes, or removes the photo. */
export function ProfilePhotoHeader({ photo, initial, children }: ProfilePhotoHeaderProps) {
  const update = useUpdateMyPhoto();
  const fileRef = useRef<HTMLInputElement | null>(null);
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const pictureRef = useRef<HTMLDivElement | null>(null);
  const [choicesOpen, setChoicesOpen] = useState(false);
  const [error, setError] = useState('');
  const label = photo ? 'Change or remove your photo' : 'Add your photo';

  useEffect(() => {
    if (!choicesOpen) return;
    const closeOnOutsideClick = (event: MouseEvent) => {
      if (!pictureRef.current?.contains(event.target as Node)) setChoicesOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      setChoicesOpen(false);
      buttonRef.current?.focus();
    };
    window.addEventListener('mousedown', closeOnOutsideClick);
    window.addEventListener('keydown', closeOnEscape);
    return () => {
      window.removeEventListener('mousedown', closeOnOutsideClick);
      window.removeEventListener('keydown', closeOnEscape);
    };
  }, [choicesOpen]);

  function pickFile() {
    setChoicesOpen(false);
    buttonRef.current?.focus();
    fileRef.current?.click();
  }

  async function chooseFile(file: File | undefined) {
    if (!file) return;
    setError('');
    let next: string;
    try {
      next = await toProfilePhoto(file);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'This image could not be opened.');
      return;
    }
    update.mutate(next, { onError: () => setError('Could not save your photo. Try again.') });
  }

  function removePhoto() {
    setChoicesOpen(false);
    buttonRef.current?.focus();
    setError('');
    update.mutate(null, { onError: () => setError('Could not remove your photo. Try again.') });
  }

  return (
    <>
      <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
        <div ref={pictureRef} style={{ position: 'relative', flexShrink: 0 }}>
          <button
            ref={buttonRef}
            type="button"
            title={label}
            aria-label={label}
            aria-expanded={photo ? choicesOpen : undefined}
            // Not `disabled`: that would drop keyboard focus while saving.
            aria-disabled={update.isPending}
            onClick={() => {
              if (update.isPending) return;
              if (photo) setChoicesOpen((open) => !open);
              else pickFile();
            }}
            style={{
              width: 44,
              height: 44,
              padding: 0,
              border: 'none',
              borderRadius: '50%',
              background: 'var(--color-primary)',
              color: '#fff',
              fontWeight: 700,
              fontSize: '16px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              cursor: update.isPending ? 'progress' : 'pointer',
              opacity: update.isPending ? 0.6 : 1,
            }}
          >
            {photo ? (
              <img
                src={photo}
                alt=""
                style={{ width: '100%', height: '100%', borderRadius: '50%', objectFit: 'cover' }}
              />
            ) : initial}
            <span
              aria-hidden="true"
              style={{
                position: 'absolute',
                right: -4,
                bottom: -4,
                width: 20,
                height: 20,
                borderRadius: '50%',
                border: '1px solid var(--color-border)',
                background: 'var(--color-surface)',
                color: 'var(--color-text)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <Camera size={11} />
            </span>
          </button>
          {photo && choicesOpen && (
            <div
              style={{
                position: 'absolute',
                top: 'calc(100% + 8px)',
                left: 0,
                zIndex: 1,
                padding: 4,
                borderRadius: 10,
                border: '1px solid var(--color-border)',
                background: 'var(--color-surface)',
                boxShadow: 'var(--shadow-md)',
              }}
            >
              <button type="button" onClick={pickFile} style={{ ...CHOICE_STYLE, color: 'var(--color-text)' }}>
                <Camera size={14} />
                <span>Change photo</span>
              </button>
              <button type="button" onClick={removePhoto} style={{ ...CHOICE_STYLE, color: 'var(--color-danger)' }}>
                <Trash2 size={14} />
                <span>Remove photo</span>
              </button>
            </div>
          )}
        </div>
        {children}
      </div>
      <input
        ref={fileRef}
        type="file"
        accept="image/*"
        aria-label="Profile photo"
        hidden
        onChange={(event) => {
          void chooseFile(event.target.files?.[0]);
          event.target.value = '';
        }}
      />
      {error && (
        <div role="alert" style={{ marginTop: 10, maxWidth: 240, fontSize: '0.76rem', color: 'var(--color-danger)' }}>
          {error}
        </div>
      )}
    </>
  );
}
