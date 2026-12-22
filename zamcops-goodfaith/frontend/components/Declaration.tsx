/** The box a member ticks before anything is sent to ZAMCOPS. The letter of clearance repeats it. */
export function Declaration({ checked, onChange }: { checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="field">
      <label className="consent">
        <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
        <span>I confirm that everything I am submitting is true, accurate and complete, and that nobody else&apos;s rights are left out. ZAMCOPS is not responsible for any claim, dispute or loss that comes from information that is false, incomplete or left out.</span>
      </label>
    </div>
  );
}
