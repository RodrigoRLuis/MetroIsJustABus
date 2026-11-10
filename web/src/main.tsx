import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

export async function getHealth(url: string): Promise<{ status: string }> {
  const response = await fetch(`${url}/health`);
  if (!response.ok) {
    throw new Error(`Backend health request failed with ${response.status}`);
  }
  return response.json() as Promise<{ status: string }>;
}

function App() {
  return <main><h1>MetroIsJustABus</h1><p>Platform foundation ready.</p></main>;
}

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(<StrictMode><App /></StrictMode>);
}
