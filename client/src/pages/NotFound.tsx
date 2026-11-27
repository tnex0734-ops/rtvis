import { LinkButton } from "../components/ui";

export default function NotFound() {
  return (
    <div className="flex flex-col items-center py-24 text-center">
      <p className="font-mono text-[12px] tracking-[0.2em] text-signal-400 uppercase">404 · no signal</p>
      <h1 className="mt-3 text-2xl font-semibold text-ink-50">This page does not exist</h1>
      <p className="mt-2 max-w-md text-[13.5px] text-ink-300">The address may be mistyped, or the record it pointed to was deleted under the retention policy.</p>
      <LinkButton to="/" variant="primary" className="mt-6">
        Back to Start here
      </LinkButton>
    </div>
  );
}
