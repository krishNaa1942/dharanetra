import { Component } from "react";
import type { ErrorInfo, ReactNode } from "react";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  error: Error | null;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("Dashboard error:", error, info.componentStack);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="notice">
          <strong>Something went wrong rendering this view.</strong>{" "}
          {this.state.error.message} — the data layer keeps polling, so reload or switch tabs.
        </div>
      );
    }
    return this.props.children;
  }
}