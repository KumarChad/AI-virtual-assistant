import { act } from "react";
import ReactDOM from "react-dom/client";

jest.mock(
  "react-router-dom",
  () => {
    const React = require("react");

    return {
      BrowserRouter: ({ children }) => <div>{children}</div>,
      Routes: ({ children }) => <div>{children}</div>,
      Route: ({ element }) => <>{element}</>,
      Navigate: () => <div>Redirect</div>,
    };
  },
  { virtual: true }
);

jest.mock("./pages/AIAssistant", () => () => <div>Assistant page</div>);
jest.mock("./pages/AlarmPage", () => () => <div>Alarm page</div>);
jest.mock("./pages/LoginPage", () => () => <div>Login page</div>);
jest.mock("./pages/SignUp", () => () => <div>Signup page</div>);
jest.mock("./pages/CalendarPage", () => () => <div>Calendar page</div>);
jest.mock("./Components/NotificationManager", () => () => <div>Notification manager</div>);

import App from "./App";

describe("App", () => {
  let container;
  let root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = ReactDOM.createRoot(container);
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
    container = null;
  });

  test("renders the routed pages inside the app container", async () => {
    await act(async () => {
      root.render(<App />);
    });

    expect(container.textContent).toMatch(/assistant page/i);
    expect(container.textContent).toMatch(/login page/i);
  });
});
