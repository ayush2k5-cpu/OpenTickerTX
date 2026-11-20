import { useParams } from "react-router";
import Placeholder from "./Placeholder";

export default function Stock() {
  const { symbol } = useParams();
  return <Placeholder title={symbol ?? "Stock"} />;
}
