import { hydrate, render } from "solid-js/web";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/ui.css";
import App from "./App";

const root = document.getElementById("app");
if (root) {
  if (root.firstElementChild) hydrate(() => <App />, root);
  else render(() => <App />, root);
}
