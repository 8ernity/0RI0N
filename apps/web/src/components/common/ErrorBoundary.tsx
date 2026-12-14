"use client";

import React from "react";

interface ErrorBoundaryProps {
  children: React.ReactNode;
  /** Shown instead of the children when one of them throws while rendering. */
  fallback: React.ReactNode | ((error: Error) => React.ReactNode);
}

interface ErrorBoundaryState {
  error: Error | null;
}

/**
 * Keeps a failure in one piece of the interface from blanking the whole app. Without a
 * boundary, React unmounts the entire tree when a component throws while rendering.
 */
export class ErrorBoundary extends React.Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error): void {
    console.error("A part of the ORION interface failed to render:", error);
  }

  render(): React.ReactNode {
    if (this.state.error) {
      const { fallback } = this.props;
      return typeof fallback === "function" ? fallback(this.state.error) : fallback;
    }
    return this.props.children;
  }
}
