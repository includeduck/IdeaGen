export {}

declare global {
  interface Window {
    __CONFIG__?: {
      apiBaseUrl?: string
    }
  }
}
