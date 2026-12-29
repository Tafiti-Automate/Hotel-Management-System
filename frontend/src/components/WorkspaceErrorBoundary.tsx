import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Icon } from './Icon'

interface Props {
  children: ReactNode
  onHome: () => void
}

interface State {
  failed: boolean
  chunkFailed: boolean
}

/** Prevent a failing business screen from taking down the entire ERP shell. */
export default class WorkspaceErrorBoundary extends Component<Props, State> {
  state: State = { failed: false, chunkFailed: false }

  static getDerivedStateFromError(error: Error): State {
    return { failed: true, chunkFailed: /chunkloaderror|loading chunk|failed to load chunk|failed to fetch dynamically imported module|error loading dynamically imported module/i.test(String(error)) }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    if (process.env.NODE_ENV !== 'production') {
      console.error('Workspace rendering error', error, info.componentStack)
    }
  }

  private retry = () => {
    this.setState({ failed: false, chunkFailed: false })
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <section className="neo-screen-failure" role="alert">
        <div className="neo-screen-failure-icon"><Icon name="error_outline" size={28} /></div>
        <h2>This workspace could not be displayed</h2>
        <p>{this.state.chunkFailed?'The screen could not be downloaded. Reload the application to fetch the latest version; unsaved form entries may be discarded.':'Try opening the workspace again or return to the overview.'}</p>
        <div className="neo-screen-failure-actions">
          {this.state.chunkFailed?<button type="button" onClick={()=>window.location.reload()}>Reload application</button>:<button type="button" onClick={this.retry}>Try again</button>}
          <button type="button" onClick={this.props.onHome}>Back to overview</button>
        </div>
      </section>
    )
  }
}
