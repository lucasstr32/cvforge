import { StatusPageView } from "../components/StatusPageView";

export default function NotFound() {
  return (
    <StatusPageView
      title="Page not found"
      message="This page does not exist, or it was deleted."
    />
  );
}
