{
  perSystem =
    { pkgs, ... }:
    {
      make-shells.default = {
        packages = [
          pkgs.uv
          pkgs.valkey
        ];
      };

      treefmt.programs = {
        black.enable = true;
      };
    };
}
