import type { Metadata } from "next";
import PlanBoard from "@/components/plans/PlanBoard";

export const metadata: Metadata = {
  title: "Plans — Orchestr",
};

export default function PlansPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-zinc-50">Plans</h1>
        <p className="mt-1 text-sm text-zinc-500">
          Goals Orchestr breaks into steps and executes with your tools.
        </p>
      </div>
      <PlanBoard />
    </div>
  );
}
