import "solid-js";

declare module "solid-js" {
  namespace JSX {
    interface ExplicitAttributes {
      value: string;
    }
  }
}
