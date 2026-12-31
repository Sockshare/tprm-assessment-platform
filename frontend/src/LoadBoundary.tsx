import { Component, type ReactNode } from "react";

/** Keeps one failed screen (or a screen whose download failed) from blanking the whole platform. */
export default class LoadBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="p-6">
        <div className="alert-banner" role="alert">
          This screen could not be opened: {this.state.error.message}{" "}
          <button type="button" className="btn btn-sm" onClick={() => window.location.reload()}>
            Reload
          </button>
        </div>
      </div>
    );
  }
}
