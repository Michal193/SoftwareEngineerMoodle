// AB#281: keeps a crash in one screen from turning the whole page blank.
//   <ErrorBoundary> ... </ErrorBoundary>
//   fallback - optional, replaces the default message
import { Component } from 'react'

export default class ErrorBoundary extends Component {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (!this.state.failed) return this.props.children
    // React already writes the technical details to the browser console, for developers.
    return <section dir="rtl">
      {this.props.fallback ??
        <p role="alert">אירעה תקלה בהצגת המסך. אפשר לנסות שוב או לעבור למסך אחר.</p>}
      <button type="button" onClick={() => this.setState({ failed: false })}>ניסיון חוזר</button>
    </section>
  }
}
