import React, { Suspense } from "react";
import { BillingPage } from "../../components/billing/BillingPage";

export default function BillingRoutePage() {
  return (
    <Suspense
      fallback={
        <div
          className="flex h-full w-full items-center justify-center text-sm"
          style={{
            backgroundColor: "var(--orion-bg)",
            color: "var(--orion-text-secondary)",
          }}
        >
          Loading Subscription &amp; Billing...
        </div>
      }
    >
      <BillingPage />
    </Suspense>
  );
}
