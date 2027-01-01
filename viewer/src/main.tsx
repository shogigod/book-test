// Web entry point: mount the React Native book viewer.
import { AppRegistry } from "react-native-web";
import ViewerApp from "./ViewerApp";

const rootTag = document.getElementById("root");
if (!rootTag) throw new Error("missing #root element");

AppRegistry.registerComponent("shogigod-book", () => ViewerApp);
AppRegistry.runApplication("shogigod-book", { rootTag });
