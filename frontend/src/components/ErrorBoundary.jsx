import { Component } from 'react';
import { isChunkError, reloadForUpdate } from '../lib/lazyRetry';
import { reportError } from '../lib/report';

/** Stops one broken screen from blanking the whole app, and shows what went wrong. */
export default class ErrorBoundary extends Component {
  state = { error: null };
  static getDerivedStateFromError(error) { return { error }; }
  componentDidCatch(error, info) {
    console.error('Screen crashed:', error, info?.componentStack);
    if (isChunkError(error)) reloadForUpdate();
    else reportError({ kind: 'crash', message: error?.message || String(error), stack: `${error?.stack || ''}\n${info?.componentStack || ''}`, source: String(info?.componentStack || '').trim().split('\n')[0]?.trim() });
  }
  componentDidUpdate(prev) { if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null }); }
  render() {
    if (!this.state.error) return this.props.children;
    if (isChunkError(this.state.error)) {
      return (
        <div className="wrap page">
          <div className="alert" role="status">
            <strong>PrintHub was just updated.</strong>
            <p style={{ margin: '.4rem 0' }}>Reload to get the newest version.</p>
            <button className="btn primary" onClick={() => window.location.reload()}>Reload</button>
          </div>
        </div>
      );
    }
    return (
      <div className="wrap page">
        <div className="alert error" role="alert">
          <strong>This screen hit a problem.</strong>
          <p style={{ margin: '.4rem 0', overflowWrap: 'anywhere' }}>{String(this.state.error?.message || this.state.error)}</p>
          <button className="btn primary" onClick={() => window.location.reload()}>Reload</button>
        </div>
      </div>
    );
  }
}
