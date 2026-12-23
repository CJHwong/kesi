export type QuickMessage = { text: string; needsEnter: boolean; name?: string }
export type QuickStyle = 'compact' | 'boxed'

declare module 'claude-code' {
  interface PluginState {
    'quick-messages': {
      messages: Shaped<QuickMessage[]>
      style: QuickStyle
      // The text the row offers to save, or null.
      offer: string | null
    }
  }
}
