export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[1fr_minmax(28rem,36rem)]">
      <section className="hidden flex-col justify-between bg-ink p-12 text-white lg:flex">
        <p className="font-display text-2xl font-semibold">MedGuardian</p>
        <div className="max-w-md">
          <p className="font-display text-4xl leading-tight">
            Your lab results and medicines, read together.
          </p>
          <p className="mt-4 text-white/75">
            Upload a blood report, check what was read from it, and see how the model rates interaction
            risk between the medicines you take, given your kidney and liver results.
          </p>
        </div>
      </section>
      <main className="flex flex-col justify-center px-6 py-10 sm:px-12">
        <div className="mx-auto w-full max-w-sm">
          {children}
        </div>
      </main>
    </div>
  );
}
