# Ember images

Official database images with Ember's sensor installed. Without Ember's settings an image behaves like the official
image it extends. With them, the database reports its statements and logins to Ember.

| Image | PostgreSQL | Debian | Platform |
|---|---|---|---|
| `ember-postgres:17-trixie` | 17 | 13 (trixie) | linux/amd64 |
| `ember-postgres:17-bookworm` | 17 | 12 (bookworm) | linux/amd64 |

The images are not published yet: [build them](#build-and-test) from this repository.

## Run

Create a connection key for the database cluster in Ember's console and save it to a file, here `ember.key`:

```yaml
services:
  db:
    image: ember-postgres:17-trixie
    environment:
      POSTGRES_PASSWORD_FILE: /run/secrets/postgres_password
      EMBER_NODE: shop-db
      EMBER_ADDRESSES: db:5432
    secrets: [postgres_password, ember_key]
    volumes:
      - data:/var/lib/postgresql/data
secrets:
  postgres_password:
    file: ./postgres_password
  ember_key:
    file: ./ember.key
volumes:
  data:
```

The container needs outbound HTTPS to the edge API that the key names. Everything else, such as `POSTGRES_*`
variables, setup scripts and server arguments, works as in the [official image](https://hub.docker.com/_/postgres).

## Settings

| Variable | |
|---|---|
| `EMBER_NODE` | Name of the database cluster in Ember. Turns the sensor on. |
| `EMBER_ADDRESSES` | Required with `EMBER_NODE`: every address services connect to, separated by commas, such as `db:5432`. Ember uses them to join statements to the requests that ran them. |
| `EMBER_KEY_FILE` | Absolute path of the connection key. Default: `/run/secrets/ember_key`. |
| `EMBER_API_URL` | Edge API URL, replacing the one in the key. |

- **The key is only read from a file.** `EMBER_KEY` is ignored with a warning, because environment variables show up
  in `docker inspect`.
- **Key permissions.** A key that only root can read is copied to memory (`/dev/shm`), readable by `postgres` only. A
  container that does not start as root cannot do that: make the key readable by its user, for example with `fsGroup`
  in Kubernetes.
- **Mistakes never stop the database.** With a missing setting or an unreadable key it starts without Ember and logs a
  line beginning with `ember:`. The sensor logs an invalid name, address or URL the same way.
- **An invalid key or an unreachable platform is not logged.** The database runs normally and nothing arrives: check in
  Ember's console that the cluster's activity appears.
- **`shared_preload_libraries` is kept.** Ember is added to the libraries that `postgresql.conf`, `ALTER SYSTEM` or the
  server's arguments list, each time the container starts. Nothing is written to the data directory.
- **Setup is not captured.** A new database is created, and its setup scripts run, before the sensor is loaded.

## Use an existing data directory

Use the image with the same PostgreSQL major version **and the same Debian release** as the image that created the data.
Another Debian release can sort text differently, which corrupts indexes on text columns until they are rebuilt with
`REINDEX`. To see the release in use, run `cat /etc/os-release` in the current container.

To go back, start the official image again: the data directory has no Ember settings in it.

## Build and test

Use GNU Make, Docker with BuildKit, Python 3, curl, the GitHub CLI and shellcheck, on Linux. The sensor's release comes
from a private repository, so `gh` needs access to `cloudproud/ember.postgresql`.

```shell
make -C postgres build VARIANT=17-bookworm
make -C postgres lint test-all
```

The tests start the image with a local stand-in for the platform. They need no Ember account.

What an image contains is pinned in `postgres/`:

- `bases`: the official image of each variant, by digest.
- `sensor.version` and `sensor.sha256`: the [sensor](https://github.com/cloudproud/ember.postgresql)'s release.
- `runtime.version` and `runtime.sha256`: the public
  [runtime](https://github.com/cloudproud/ember.runtime/releases) release whose tools the tests use.
