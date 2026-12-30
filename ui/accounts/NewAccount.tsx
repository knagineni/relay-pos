// Collects the name and region for a new synthetic account. App submits the form.

export function NewAccount({
  busy,
  accountName,
  setName,
  region,
  setRegion,
  onCreate,
}: {
  busy: boolean;
  accountName: string;
  setName: (s: string) => void;
  region: string;
  setRegion: (s: string) => void;
  onCreate: () => void;
}) {
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onCreate();
      }}
    >
      <p>Use only made-up names. This account starts with no lines.</p>
      <label>
        Account holder name
        <input
          data-initial-focus
          required
          minLength={2}
          maxLength={50}
          value={accountName}
          onChange={(e) => setName(e.target.value)}
          placeholder="Demo customer"
        />
      </label>
      <label>
        Store region
        <select value={region} onChange={(e) => setRegion(e.target.value)}>
          <option>WEST</option>
          <option>EAST</option>
        </select>
      </label>
      <button className="primary wide" disabled={busy}>
        Create wireless account
      </button>
    </form>
  );
}
