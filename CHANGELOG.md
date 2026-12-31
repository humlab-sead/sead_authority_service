# [2.6.0](https://github.com/humlab-sead/sead_authority_service/compare/v2.5.0...v2.6.0) (2026-12-31)


### Features

* **config:** add a caller for the change request ID tool ([d818976](https://github.com/humlab-sead/sead_authority_service/commit/d8189762d9733f86e452bac406395ae87cd4fab8))
* **llm:** add cached batch translation for reconciliation queries ([d680b40](https://github.com/humlab-sead/sead_authority_service/commit/d680b40d020d1ad68b11a77ede8d0fbdf37c36df))
* **scripts:** add reconciliation translation benchmark ([8fcbed3](https://github.com/humlab-sead/sead_authority_service/commit/8fcbed356d0677626da01bb792e9898d3ed20f0c))
* **reconcile:** make translation cache concurrency-safe and deadline-aware ([f887846](https://github.com/humlab-sead/sead_authority_service/commit/f88784693a7717562231c0e771b6b3025e9ca9b3))
* **reconcile:** translate query labels before matching ([de5f2d7](https://github.com/humlab-sead/sead_authority_service/commit/de5f2d71c847033b03f47e9014f0b1b716d6ab4b))

# [2.5.0](https://github.com/humlab-sead/sead_authority_service/compare/v2.4.0...v2.5.0) (2026-12-29)


### Bug Fixes

* **workflow:** poll for pull request checks before merging ([e1ea1a7](https://github.com/humlab-sead/sead_authority_service/commit/e1ea1a7c29dba44c647c4d61205870f8ddb29013))
* **release:** sync uv.lock during version bumps ([a8773f5](https://github.com/humlab-sead/sead_authority_service/commit/a8773f53b82847cec183663115de7ea16f30ca77))


### Features

* **deployment:** add unified container and systemd control script ([adbbfe1](https://github.com/humlab-sead/sead_authority_service/commit/adbbfe14cea329c500dc24e8e8f895bad5872f2e))
* **security:** complete phase 2 private access paths ([a31cc98](https://github.com/humlab-sead/sead_authority_service/commit/a31cc984b4fc2e6662a55d8b8bf21146430dd467))
* **identity:** enable the cutover operations in the identity policy ([82eda18](https://github.com/humlab-sead/sead_authority_service/commit/82eda187a240b62c346dc842b51f215100caf05d))
* **identity:** let the policy check send a caller token ([6dfffb7](https://github.com/humlab-sead/sead_authority_service/commit/6dfffb729b76b2cf7715f61e1962461dc3e56f0a))
* **workflow:** promote staging to main with the shared scripts ([f8ee1ef](https://github.com/humlab-sead/sead_authority_service/commit/f8ee1ef9940417bfc35db216ee3b62e457bbf2af))
* **security:** require caller tokens on all routes except is_alive ([bab9f3e](https://github.com/humlab-sead/sead_authority_service/commit/bab9f3e1c8416563e230bd735ef8bedfde4adbdb))

# [2.4.0](https://github.com/humlab-sead/sead_authority_service/compare/v2.3.0...v2.4.0) (2026-12-23)


### Features

* **identity:** require manual confirmation for identity changes ([46384e9](https://github.com/humlab-sead/sead_authority_service/commit/46384e92a8860dfbe47d4e0389bc8cc0f4e48cca))

# [2.3.0](https://github.com/humlab-sead/sead_authority_service/compare/v2.2.0...v2.3.0) (2026-12-21)


### Features

* **identity:** turn on SIMS operations for the taxonomy types ([c0b8e49](https://github.com/humlab-sead/sead_authority_service/commit/c0b8e498e4a79bd6b8324999cdb8ee12f846b7e9))

# [2.2.0](https://github.com/humlab-sead/sead_authority_service/compare/v2.1.0...v2.2.0) (2026-12-20)


### Bug Fixes

* **identity:** bind any approved ID not invalidated and accept ID 0 ([d6943b0](https://github.com/humlab-sead/sead_authority_service/commit/d6943b0539e3b6bf6c28fdf152d6d6c280c0eaa1)), closes [#110](https://github.com/humlab-sead/sead_authority_service/issues/110)
* **identity:** keep SEAD locked until the backfill commits ([0c8a4c1](https://github.com/humlab-sead/sead_authority_service/commit/0c8a4c1fedf486c47006bf5b8a196d25e1d5b70d))
* **config:** let shape shifter register provider scope contracts ([4201259](https://github.com/humlab-sead/sead_authority_service/commit/42012593894f4bb35779303a786f3187523c174d))
* **identity:** refuse boolean approved IDs and update the design text ([9d9e3d0](https://github.com/humlab-sead/sead_authority_service/commit/9d9e3d0ba2275b4c9bd747f7d7b32f5411803339))


### Features

* **identity:** backfill SEAD rows into SIMS and check coverage ([b282279](https://github.com/humlab-sead/sead_authority_service/commit/b282279e5c17c3e4556781dee0629c7dc52be7f2))
* **identity:** complete the identity policy and add a policy check ([2316e1e](https://github.com/humlab-sead/sead_authority_service/commit/2316e1e0db2068c8d23b756e836aba0a6b84b617))
* **identity:** generate the identity entity set from the target model ([dda9d5c](https://github.com/humlab-sead/sead_authority_service/commit/dda9d5c68ca7fcc4de35e3a99007ce8de0d9f405))

# [2.1.0](https://github.com/humlab-sead/sead_authority_service/compare/v2.0.2...v2.1.0) (2026-12-16)


### Features

* **identity:** reject abandoned proposed binding sets ([a3c043c](https://github.com/humlab-sead/sead_authority_service/commit/a3c043c3e9483ab7c322a47c93694bf83e0124f9))

## [2.0.2](https://github.com/humlab-sead/sead_authority_service/compare/v2.0.1...v2.0.2) (2026-12-09)


### Bug Fixes

* **config:** allow new feature_type identities as on the host ([6480dcb](https://github.com/humlab-sead/sead_authority_service/commit/6480dcbe25a51b63504fafc72cca8536c3b2fa56))

## [2.0.1](https://github.com/humlab-sead/sead_authority_service/compare/v2.0.0...v2.0.1) (2026-12-09)


### Bug Fixes

* **ci:** keep a moved staging tag from failing the release ([c6a0ce6](https://github.com/humlab-sead/sead_authority_service/commit/c6a0ce693730030ae454778221f5ab72ce20b34f))

# [2.0.0](https://github.com/humlab-sead/sead_authority_service/compare/v1.7.0...v2.0.0) (2026-12-09)


### Bug Fixes

* **settings:** add attribution section for commit and PR tracking ([5563c5f](https://github.com/humlab-sead/sead_authority_service/commit/5563c5fd703ba064338a5f2915e94f903ef2a4e0))
* **identity:** bind a repeated source identity once per batch ([2b45518](https://github.com/humlab-sead/sead_authority_service/commit/2b4551846a93e0bc0daddb969e93a81c98ef12d0)), closes [#83](https://github.com/humlab-sead/sead_authority_service/issues/83)
* **scripts:** check disposable database readiness over TCP ([da41fae](https://github.com/humlab-sead/sead_authority_service/commit/da41fae3a1ae3b983be66cba4777d91d9be75af6))
* **identity:** grant the service role access to sead_identity on install ([b910a94](https://github.com/humlab-sead/sead_authority_service/commit/b910a94d18a3241cae2a07f2858cd167e4a83456))
* **identity:** pass a source label to reference errors ([556d2fe](https://github.com/humlab-sead/sead_authority_service/commit/556d2fe641f9329b1c41697beb18a4ae394dffa8))
* **api:** report database errors and grant usage on public schema ([e7558b4](https://github.com/humlab-sead/sead_authority_service/commit/e7558b4ad8252ea3aef8183f68b7e3fe919bcd1a))
* **identity:** validate shared references in bind and avoid duplicate bindings ([ef9fb34](https://github.com/humlab-sead/sead_authority_service/commit/ef9fb342007f3d86c650566c6667c16c0b3da59d))


### Features

* **deployment:** add backup and restore of the sead_identity schema ([68318c9](https://github.com/humlab-sead/sead_authority_service/commit/68318c91c94ba2bbb69708059aa41bb9f3a655db))
* **identity:** add database rebuild script that keeps identities ([7ca1015](https://github.com/humlab-sead/sead_authority_service/commit/7ca1015d7cc794ab2d19ff32a26de44d058a40a4))
* **config:** connect to the identity database separately ([112996c](https://github.com/humlab-sead/sead_authority_service/commit/112996ce6ff68541d79fbed77d5e9e2b0eeb141a))
* **deployment:** let the rebuild script skip the authority install ([2b74157](https://github.com/humlab-sead/sead_authority_service/commit/2b74157cab2978df38a8c928e6268fbe04d5a964))
* **schema:** point identity tools at the identity database ([92dc649](https://github.com/humlab-sead/sead_authority_service/commit/92dc649d7d5669a2d3b10ae20c62de47734bbba5))
* **schema:** publish deployable schema SQL files with releases ([d22bf6d](https://github.com/humlab-sead/sead_authority_service/commit/d22bf6d7c7aea5de303b860bb40ebab76e903b8a)), closes [#95](https://github.com/humlab-sead/sead_authority_service/issues/95)
* **suggest:** return record values with the flyout preview ([db33eea](https://github.com/humlab-sead/sead_authority_service/commit/db33eeaed43545f4ee256367fce8dbef06179f28))
* **identity:** support same-batch shared identities ([6d68aef](https://github.com/humlab-sead/sead_authority_service/commit/6d68aefcf418044406f195c718c418ea2bff0087))


### BREAKING CHANGES

* **schema:** identity install, backup and restore tools read
SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_* and no longer the SEAD variables.
scripts/rebuild_database_with_identity.sh is now scripts/rebuild_sead_database.sh
and keeps no identities. Sync the deployment bundle after upgrading.
* **config:** options:identity_database is required. Before upgrading, add the
block to a mounted config.yml and the five SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_*
variables to .env. Until the shared identity database is created, set them to the
current SEAD database.

# [1.7.0](https://github.com/humlab-sead/sead_authority_service/compare/v1.6.0...v1.7.0) (2026-11-24)


### Bug Fixes

* **deployment:** add --omit-dir-times to target rsync to suppress spurious directory timestamp diffs ([28ab4d1](https://github.com/humlab-sead/sead_authority_service/commit/28ab4d18da860a948bacaf2fbf45fb72bf32f05e))
* **reconciliation:** address candidate verification review findings ([6038f1e](https://github.com/humlab-sead/sead_authority_service/commit/6038f1eb3b8a8f98783573c9304e39dfd1e800f3))
* **reconciliation:** address PR 44 review findings ([13738a3](https://github.com/humlab-sead/sead_authority_service/commit/13738a31b6f06d575dd0f65ceff5c38251ee05d4))
* **reconciliation:** bound target id parsing and reuse id path ([abefb4f](https://github.com/humlab-sead/sead_authority_service/commit/abefb4ffca4bc38cb56c826a56e80ff3ccafc112))
* **graphify:** detect LLM runs from .graphify_analysis.json in status ([4b73623](https://github.com/humlab-sead/sead_authority_service/commit/4b736238b7b411a8964d6f9b34fe8c788384b5e8))
* **deployment:** drop redundant sync banner and suppress make directory messages ([116d9d0](https://github.com/humlab-sead/sead_authority_service/commit/116d9d030a4c77f6233de9f59605aa7e48eb578b))
* **ci:** grant artifact-metadata to the release image build ([77c2c15](https://github.com/humlab-sead/sead_authority_service/commit/77c2c150e935a74ef79370eec60f833e98fdf96d))
* **reconciliation:** list only configured types in record discovery ([e58adbb](https://github.com/humlab-sead/sead_authority_service/commit/e58adbb977e5a63bb9070e2be4a5fbaf58b960c0)), closes [#55](https://github.com/humlab-sead/sead_authority_service/issues/55)
* **config:** make deployment configuration drift-safe ([40ac795](https://github.com/humlab-sead/sead_authority_service/commit/40ac7955227f56a4230a90af72323d2987ab9c61)), closes [#48](https://github.com/humlab-sead/sead_authority_service/issues/48)
* **build:** make schema targets importable ([6c284ce](https://github.com/humlab-sead/sead_authority_service/commit/6c284cee7f96e12bdab39fe477ab654f7fc3f3fe))
* **reconciliation:** match whole parent labels for supplied context ([062f33f](https://github.com/humlab-sead/sead_authority_service/commit/062f33fee1460c8cd908d7f94ef06d0df7f4d509))
* **site:** normalize name_sim to float in fetch_site_by_national_id and add corresponding tests ([037443e](https://github.com/humlab-sead/sead_authority_service/commit/037443e7afff955a997c04ccf56fa7e35ad79a50))
* **makefile:** pass the generator's --all-entities flag ([ac5cf54](https://github.com/humlab-sead/sead_authority_service/commit/ac5cf54e5357811aecfab117fcda4d6fac66a69f))
* **identity:** PR 40 review fixes ([99ee4d8](https://github.com/humlab-sead/sead_authority_service/commit/99ee4d8f05b639ab02027ddd0d996ee474d08dea))
* **identity:** ship policy file with the deployment config bundle ([1443783](https://github.com/humlab-sead/sead_authority_service/commit/14437835b2e66d5bf24a291d26c7fd5d44119436))
* **sync-to-deploy:** suppress output during rsync and preserve source modification times ([d4ba3a8](https://github.com/humlab-sead/sead_authority_service/commit/d4ba3a85f7b6ca9addc10b585769e8281b678be4))
* **deployment:** suppress staging rsync itemize output for throwaway temp directory ([8cc10a8](https://github.com/humlab-sead/sead_authority_service/commit/8cc10a8d5de38b2a9faf51f9233cf99ca8a51956))
* update dependency overrides to use lambda functions for mocks ([0581578](https://github.com/humlab-sead/sead_authority_service/commit/0581578ebd5272e144dbb711dcc1b2cc314030c8))
* **tests:** update geonames options path in repository config test ([320c267](https://github.com/humlab-sead/sead_authority_service/commit/320c267aeb19ea90dc49f8657dc2b161192c5eab))
* update permissions for artifact metadata and improve GHCR login process ([1886b67](https://github.com/humlab-sead/sead_authority_service/commit/1886b6783833f18ecf50d5fb2c20644c5460809c))


### Features

* add a leaner deploy setup without build tools ([5b5dbd3](https://github.com/humlab-sead/sead_authority_service/commit/5b5dbd36b3667b9f8f1a81fd15acbc721c90efce))
* **reconciliation:** add bounded record selection for pilot types ([1f3f1b8](https://github.com/humlab-sead/sead_authority_service/commit/1f3f1b8470e44b1d0730fb9d8b00e3318ec588eb))
* **reconciliation:** add context-scoped classifiers and lookups ([5598304](https://github.com/humlab-sead/sead_authority_service/commit/5598304c7864f20bd35e67dd90a9b38b03a4bbbe)), closes [#59](https://github.com/humlab-sead/sead_authority_service/issues/59)
* add environment variable for GH_TOKEN in artifact attestation step ([99157e6](https://github.com/humlab-sead/sead_authority_service/commit/99157e6d22ddccf97474a1b71f635d3bf27c69f8))
* **workflow:** add quiet output, merge command, and promote target ([ffd6dae](https://github.com/humlab-sead/sead_authority_service/commit/ffd6dae88b92e9c3e4d2dbabf9d6ea1580266c5c))
* **schema:** add read-access grants to authority schema deployment ([4fb9b22](https://github.com/humlab-sead/sead_authority_service/commit/4fb9b22c65e4bfc41619b5984af48cbd1af77339))
* **schema:** deploy both schemas by default ([465b581](https://github.com/humlab-sead/sead_authority_service/commit/465b581de6aa02a130a559fcb8a459dd8ca69301)), closes [#41](https://github.com/humlab-sead/sead_authority_service/issues/41)
* **record-selection:** enable all capabilities for all configured types ([3509963](https://github.com/humlab-sead/sead_authority_service/commit/35099632b759df12ecc0a1529130bc38754722d0))
* **identity:** implement phase 4 reconciliation contract ([986e366](https://github.com/humlab-sead/sead_authority_service/commit/986e3665ab74968cbf7e5f7d6b9a82c1162e7db0))
* **suggestions:** implement prefix-based candidate suggestions in classifier and repository strategies ([5e19232](https://github.com/humlab-sead/sead_authority_service/commit/5e1923281d33419fb1d7379f48f4458f16e1783d))
* **reconciliation:** match label substrings in interactive search ([13ccd8e](https://github.com/humlab-sead/sead_authority_service/commit/13ccd8ef0391c410c494a078979ef8b23d0cb5f0)), closes [#61](https://github.com/humlab-sead/sead_authority_service/issues/61)
* **deployment:** print source and destination before staging sync ([2f71b3b](https://github.com/humlab-sead/sead_authority_service/commit/2f71b3b31d143fdbf50f1f5e1436e131ef39451b))
* **api:** publish supported reconciliation types in the manifest ([3a9e177](https://github.com/humlab-sead/sead_authority_service/commit/3a9e17754cdb1761117db05efce2094acf7b5d9e))
* **identity:** register provider-scope business-key contracts ([785aa04](https://github.com/humlab-sead/sead_authority_service/commit/785aa04dfc21db4569d6beb004bae1996a0b439a))
* **reconciliation:** route classifier entities through one configured path ([0732095](https://github.com/humlab-sead/sead_authority_service/commit/07320952e43c510c6d7e3838fac828f9ced030c6)), closes [#43](https://github.com/humlab-sead/sead_authority_service/issues/43)
* **llm:** support configurable OpenAI-compatible endpoints ([4ecfe54](https://github.com/humlab-sead/sead_authority_service/commit/4ecfe546de4e8b02dec67d32fafbbba7fc7a8fcd)), closes [#33](https://github.com/humlab-sead/sead_authority_service/issues/33)
* **ai:** update AI coding assistant instructions for pull request generation ([eb312d5](https://github.com/humlab-sead/sead_authority_service/commit/eb312d5c7ef0921f09f75e6b731b8885d278280a))
* **workflow:** write promotion PR descriptions straight to GitHub ([cbe361e](https://github.com/humlab-sead/sead_authority_service/commit/cbe361eb9e2c90e6fe3a8be7ad5a78ad85552bde))

# [1.6.0](https://github.com/humlab-sead/sead_authority_service/compare/v1.5.0...v1.6.0) (2026-10-22)


### Bug Fixes

* **.gitignore:** add SEAD to ignored files and ensure proper newline at end of file ([5c533b9](https://github.com/humlab-sead/sead_authority_service/commit/5c533b977ebff5d55ee276f1b031523cab5ead04))
* add type ignore comments for compatibility in various files ([6e1a943](https://github.com/humlab-sead/sead_authority_service/commit/6e1a9434c4059782ae6ea312fce03ca5e361bfe5))
* **build.sh:** add USER_UID and USER_GID as build arguments for Docker image ([8efe5b6](https://github.com/humlab-sead/sead_authority_service/commit/8efe5b6336b81211537646d58b14ea28e9e3fd68))
* **sql_queries:** cast query parameters to appropriate types for fuzzy search functions ([7d0bbd6](https://github.com/humlab-sead/sead_authority_service/commit/7d0bbd6be8f5f67155199be0f446852f99dd12b6))
* **service:** correct type hint for existing binding retrieval in IdentityService ([c377df1](https://github.com/humlab-sead/sead_authority_service/commit/c377df1a7fc563994e44e78373a7c1376a5719e4))
* disable pylint warning for unused argument in test_get_connection_missing_pool_raises ([2683532](https://github.com/humlab-sead/sead_authority_service/commit/268353225a9161b6baf1c31eacddb2c3aeb4e4f6))
* **tests:** enhance candidate structure in reconcile queries tests ([8cc0f12](https://github.com/humlab-sead/sead_authority_service/commit/8cc0f12574637247f7337daea8e4954de6f58498))
* **site:** filter out None values in distance and similarity calculations ([906ab39](https://github.com/humlab-sead/sead_authority_service/commit/906ab39e22b49f1a278d069006d174997289102a))
* **core:** remove deprecated identity SQL functions\n\nThese functions reference tables from the retired aggregate model design\n(entity_types, entity_dependencies, aggregate_definitions) that do not\nexist. Identity schema will be written fresh when implementation begins." ([5c1efc6](https://github.com/humlab-sead/sead_authority_service/commit/5c1efc633059b0fb892ab757a72556ea46facb78))
* remove unnecessary await from get_connection in _seed function ([6dc20da](https://github.com/humlab-sead/sead_authority_service/commit/6dc20da36c0437b0ea2ae61795fcd5dda9c40a09))
* **rag_hybrid:** remove unnecessary await from get_connection in MCP server instance retrieval ([57da2d7](https://github.com/humlab-sead/sead_authority_service/commit/57da2d77ea09c821dda54baae5c03539b96f9d94))
* **docs:** remove unnecessary newline in settings.json for cleaner configuration ([eee7ad9](https://github.com/humlab-sead/sead_authority_service/commit/eee7ad9cb0c2347d2df1ae461b120a07ad00abfb))
* **repository:** remove unused 'created_by' field from INSERT statement in BindingRepository ([1bb2af3](https://github.com/humlab-sead/sead_authority_service/commit/1bb2af354328831d0dc6a8cc9b094238595e4cee))
* **identity:** return target_id in resolution outcomes ([da5244f](https://github.com/humlab-sead/sead_authority_service/commit/da5244fedccf70b62cdcd1d69ec2f9dac33f9884)), closes [#20](https://github.com/humlab-sead/sead_authority_service/issues/20)
* **tests:** specify parameter types in database query for clarity ([ee49fad](https://github.com/humlab-sead/sead_authority_service/commit/ee49fad72961b6891cead396fec137635a5dcc9f))
* **tools:** specify parameter types in SQL query for clarity ([31dc617](https://github.com/humlab-sead/sead_authority_service/commit/31dc617d28c0e8a7a20d7bb2bad1818c214c9c6c))
* update .gitignore to correctly ignore deprecated directories ([f9b87d5](https://github.com/humlab-sead/sead_authority_service/commit/f9b87d559ddad3e3ed3bf34e053361f336af4543))
* update config.yml for improved environment variable handling and formatting ([71d356c](https://github.com/humlab-sead/sead_authority_service/commit/71d356c6a91b21c4c85a5f3d33c7e264952864ae))
* **query:** update fuzzy SQL query to use dynamic key for flexibility ([38d57d8](https://github.com/humlab-sead/sead_authority_service/commit/38d57d8e6dbbc22a147e632ec883c304437f4ce3))
* **tests:** update pytest configuration for test discovery and exclude directories ([d734e2f](https://github.com/humlab-sead/sead_authority_service/commit/d734e2fc0b7bf8b7ad522985d442d6ac90e5b181))
* **vscode:** update Python analysis and testing configurations in settings ([6ec70c8](https://github.com/humlab-sead/sead_authority_service/commit/6ec70c8b2458a1c19e449437b53a18ce6f759c99))
* **docs:** update references from sead_superset_model.yml to sead_standard_model.yml ([3da222d](https://github.com/humlab-sead/sead_authority_service/commit/3da222db998e93a56b06658f2e7b54d3b9e0c419))
* **.gitignore:** update SEAD entry to sead-tools for consistency ([b86fb44](https://github.com/humlab-sead/sead_authority_service/commit/b86fb447d0d2ac930b7fca20df76925b425978ba))
* **docs:** update service URL in README for clarity ([9367b7e](https://github.com/humlab-sead/sead_authority_service/commit/9367b7eafd7bb699574ef57ce5dd2dc0002c32cd))
* **vscode:** update SQL formatter to use sqlfluff for improved formatting ([5ad3932](https://github.com/humlab-sead/sead_authority_service/commit/5ad3932c83cd633f8612e69b463ee16dfbe8952f))
* **tests:** update SQL query in fuzzy search to reflect correct function name ([fe677c1](https://github.com/humlab-sead/sead_authority_service/commit/fe677c16bc084f9dfd1a0021858fd1705c85a893))
* **tests:** update SQL query in fuzzy search to specify parameter types ([30f0edb](https://github.com/humlab-sead/sead_authority_service/commit/30f0edbf93ca2445fe413351618665758994187e))
* **build.sh:** update target environment terminology from 'prod' to 'production' ([8205ce2](https://github.com/humlab-sead/sead_authority_service/commit/8205ce22d5601c6433c69c1ae61fe23b166a298a))
* **tests:** yield when identity integration is disabled ([43a9c60](https://github.com/humlab-sead/sead_authority_service/commit/43a9c60f067088d2df28b47fd1a5951c7a3e7ec6))


### Features

* add cinnection pooling ([aa21801](https://github.com/humlab-sead/sead_authority_service/commit/aa2180164ebf46963f1db28277e90ecc5e39f7e2))
* **docs:** add comprehensive sequence diagrams for SIMS workflows ([be5bd54](https://github.com/humlab-sead/sead_authority_service/commit/be5bd545f23108a8452356e7ce78a78b20686bdf))
* **docs:** add comprehensive SIMS Operations Guide for deployment and configuration ([a10441f](https://github.com/humlab-sead/sead_authority_service/commit/a10441fac2e740e9ba00e129938a474295151c62))
* **docker:** add docker-compose configuration and update .gitignore rules ([2484392](https://github.com/humlab-sead/sead_authority_service/commit/2484392231777c1ae5e7dc8324d649b2bc6b07ee))
* **makefile:** add fetch commands for OpenRefine manifest and types ([12f18d4](https://github.com/humlab-sead/sead_authority_service/commit/12f18d42ffb37b4803061c3ee0e353e0ac314fb0))
* add git check for branches ahead of dev ([47d2b5e](https://github.com/humlab-sead/sead_authority_service/commit/47d2b5e8b0abda3cbb2386891861f06b8b924000))
* **tests:** add identity test fixtures for integration testing setup ([7443707](https://github.com/humlab-sead/sead_authority_service/commit/7443707c2ad426a85dd864bbd801ef3e53e051cf))
* **tests:** add integration tests for reconciliation queries ([c50bc1f](https://github.com/humlab-sead/sead_authority_service/commit/c50bc1fb6c4c43dd5540a60410defc535e4cf22b))
* **generate_entity_schema:** add option to skip generating semantic search schemas and rename flag for all entities ([3c22881](https://github.com/humlab-sead/sead_authority_service/commit/3c2288121f6079b035541f1456949f173552dc34))
* **docs:** add quick optimization guide for Docker builds ([5047523](https://github.com/humlab-sead/sead_authority_service/commit/50475237cb4f5ab286d5f009f9aebc701b79e8e4))
* **docs:** add README for SIMS Identity Module with core operations and testing instructions ([7154a19](https://github.com/humlab-sead/sead_authority_service/commit/7154a19bc92b2947e202652e4140d95a55cc8e32))
* **schema:** add resolve batch idempotency store ([1252d17](https://github.com/humlab-sead/sead_authority_service/commit/1252d1785567377e72821093a27194c0a0211740))
* **schema:** add SIMS aggregate ID allocator and rename legacy key ([438e830](https://github.com/humlab-sead/sead_authority_service/commit/438e8301c6487a0a207401982567dfe390f22bc9))
* **docker:** add USER_UID and USER_GID build arguments for improved user management ([a9c226c](https://github.com/humlab-sead/sead_authority_service/commit/a9c226cd740746f4875f6fd48dff25b676d05f18))
* added workflow skills ([da3030c](https://github.com/humlab-sead/sead_authority_service/commit/da3030c207f9b517e6077a7a1c80d85e06c06775))
* **docker:** archive Dockerfile for pgai setup ([b460516](https://github.com/humlab-sead/sead_authority_service/commit/b460516cd8a922e9d2032f9ad363fc541868a102))
* **docs:** archive SIMS Post-Implementation Documentation Checklist ([ea98421](https://github.com/humlab-sead/sead_authority_service/commit/ea984216bbbc3d3b8496f23a9b15459a5e626abb))
* **identity:** enforce configured operations and publish capabilities ([ce71d09](https://github.com/humlab-sead/sead_authority_service/commit/ce71d09d22c7f857c78e67efe46dfa8fd896761e))
* enhance as_candidate method with logging and score calculation improvements ([7614da1](https://github.com/humlab-sead/sead_authority_service/commit/7614da107b19468c66ec33943ca985c2b24460a6))
* enhance configure_logging function with improved handler options and directory creation ([c770211](https://github.com/humlab-sead/sead_authority_service/commit/c770211cf507573586208246062f5e050001e531))
* enhance configure_logging tests with directory creation and additional handler options ([9ced770](https://github.com/humlab-sead/sead_authority_service/commit/9ced77063d59cb54ac12d1c893657160c7a5484d))
* **docs:** enhance create_schema.sh with additional options for single SQL output and semantic deployment ([e237d46](https://github.com/humlab-sead/sead_authority_service/commit/e237d4667c8d1348740e17a7cb69b7a23053ea7c))
* enhance logging configuration with console and file handlers, including rotation and retention settings ([dd56777](https://github.com/humlab-sead/sead_authority_service/commit/dd567777d9f2aaee9e007fb91bf98f87df5fd39b))
* enhance logging with backtrace and diagnose options for better error tracking ([9f06a0e](https://github.com/humlab-sead/sead_authority_service/commit/9f06a0e14c75643f913dbe0be8ffbfdaf6c912d8))
* **docs:** enhance Makefile with schema generation and deployment commands ([471a72e](https://github.com/humlab-sead/sead_authority_service/commit/471a72efcb52cd73737e372c2e47c00677815a22))
* enhance reconcile_queries with detailed candidate logging and summary ([b3ad32a](https://github.com/humlab-sead/sead_authority_service/commit/b3ad32abfe5714660e59733cb3616f2f2ce4e81e))
* **docs:** enhance schema deployment and creation scripts with improved documentation and logging ([84ff369](https://github.com/humlab-sead/sead_authority_service/commit/84ff369f9a6abc1c99d0d842cabe0d4a11f71b22))
* **build.sh:** enhance script to source environment variables from deployment folder's .env ([bf89b73](https://github.com/humlab-sead/sead_authority_service/commit/bf89b73b9d05857517c04951d8b212d704fa61ce))
* **docs:** enhance SQL scripts with improved formatting and documentation for clarity ([a43218d](https://github.com/humlab-sead/sead_authority_service/commit/a43218d6f5d819b8bc97d1b07666e7305271aa9e))
* **docs:** enhance TRACKED_ENTITIES.md with policy sync notice and coverage table ([681a11b](https://github.com/humlab-sead/sead_authority_service/commit/681a11b1fefddca71378cb0dd258063a5e69b461))
* **sql:** generate new schema ([bc9aea8](https://github.com/humlab-sead/sead_authority_service/commit/bc9aea8bafe8153ee4874d52879e972b503f6823))
* **core:** implement SIMS Phase 1 identity management system ([8210d52](https://github.com/humlab-sead/sead_authority_service/commit/8210d5206d9b7955445dba789cd02013877cd72a))
* **docs:** improve create_schema.sh with enhanced usage instructions and error handling ([4a9da4a](https://github.com/humlab-sead/sead_authority_service/commit/4a9da4afd2fa71a7eef76c9d3f36ef6f2674f0ad))
* **docs:** improve entity.sql.jinja2 formatting for better readability ([23f2824](https://github.com/humlab-sead/sead_authority_service/commit/23f282484e300354f8fbd6c8f97af624a4374a4c))
* **docs:** improve SQL view definitions and documentation formatting for consistency ([02db31e](https://github.com/humlab-sead/sead_authority_service/commit/02db31e5e775b64b2516ddf3071dffc612ab08a8))
* **core:** integrate SIMS identity management into authority service\n\n- Move SIMS design docs to docs/sims/ (requirements, design, implementation,\n  assessment, tracked entities, reference SQL)\n- Add schema/sql/identity.sql with entity metadata functions\n- Create src/identity/ package for runtime identity policy code\n- Create tests/identity/ package\n\nSIMS is now a module within the authority service rather than a\nseparate repository. The sead_identity_system repo is deprecated." ([9699747](https://github.com/humlab-sead/sead_authority_service/commit/9699747ccc2bb6fe2adae50393c3e3f78c0202f2))
* **identity:** make resolve batches atomic and replayable ([6d8842a](https://github.com/humlab-sead/sead_authority_service/commit/6d8842a0837a695e5aad3a438d57f28e618fc19a))
* **identity:** mint aggregate IDs and bind approved existing identities ([8ea6cce](https://github.com/humlab-sead/sead_authority_service/commit/8ea6ccedb6e08b953ffed81a7e45abcf5696ffaa))
* update create_db_uri to quote password for URI safety ([8e85239](https://github.com/humlab-sead/sead_authority_service/commit/8e852399640615f20b252dfcfee628c10a9b609b))
* **makefile:** update dev-deploy target to use SEAD_TOOLS_DIR variable ([7ef12d8](https://github.com/humlab-sead/sead_authority_service/commit/7ef12d8ea762a9d659d28322111c25820fd91e12))
* **docs:** update VSCode settings for improved UI consistency ([0af4827](https://github.com/humlab-sead/sead_authority_service/commit/0af4827d6d1cb9a272ed0d9e9745e9031c4b2b41))

# [1.5.0](https://github.com/humlab-sead/sead_authority_service/compare/v1.4.2...v1.5.0) (2026-01-02)


### Bug Fixes

* update authority-service version to 1.4.1 ([5efcc62](https://github.com/humlab-sead/sead_authority_service/commit/5efcc6281f75cf41778d9bb1aed2e352949ad01d))


### Features

* enhance create_db_uri to support password and update driver ([712541e](https://github.com/humlab-sead/sead_authority_service/commit/712541e14bf92a6b53a4292d99901a67f8a15a30))

## [1.4.2](https://github.com/humlab-sead/sead_authority_service/compare/v1.4.1...v1.4.2) (2026-01-02)

## [1.4.1](https://github.com/humlab-sead/sead_authority_service/compare/v1.4.0...v1.4.1) (2026-01-02)

# [1.4.0](https://github.com/humlab-sead/sead_authority_service/compare/v1.3.0...v1.4.0) (2026-01-02)


### Bug Fixes

* correct HTML formatting in render_flyout_preview function ([245e9af](https://github.com/humlab-sead/sead_authority_service/commit/245e9af27926616ed2527401c8377192a8407b55))


### Features

* add local CI test script and update Makefile ([95186b1](https://github.com/humlab-sead/sead_authority_service/commit/95186b10e3a89be31a0467946d1ae0d594630a2d))
* enhance CI workflow with uv integration and update linting rules ([f461e1a](https://github.com/humlab-sead/sead_authority_service/commit/f461e1ac822f2429e1f32bc1eacfe694a7303e0b))

# [1.3.0](https://github.com/humlab-sead/sead_authority_service/compare/v1.2.0...v1.3.0) (2026-01-02)


### Bug Fixes

* add assertion message for missing SQL query in 'values' field ([8790658](https://github.com/humlab-sead/sead_authority_service/commit/87906583def41ef5ba39a9b5188a0bf92b059ac6))
* Add configuration resolution for entity-specific settings in QueryProxy ([6fcce84](https://github.com/humlab-sead/sead_authority_service/commit/6fcce842105831a7324f151b22c7fffd987fdfe9))
* add default values to click options in workflow command ([62071e7](https://github.com/humlab-sead/sead_authority_service/commit/62071e79337b20c72f486d22c2df84c8c78b860a))
* **settings:** add missing entries to GitHub Copilot diagnostics ignore files ([54642a6](https://github.com/humlab-sead/sead_authority_service/commit/54642a62b579f0344e1c26fc024862909ed7ee4f))
* add missing import for pandas in utility.py ([3b6b2ad](https://github.com/humlab-sead/sead_authority_service/commit/3b6b2adc83947518280ab983f01f6245a7267090))
* **.gitignore:** add missing output directory to ignore list ([af532a7](https://github.com/humlab-sead/sead_authority_service/commit/af532a76ab18abb0f49278947736f2c90ab647b1))
* **DataSourceConfig:** add name attribute to data source configuration ([84a47c0](https://github.com/humlab-sead/sead_authority_service/commit/84a47c04a822045f14c70ce47335d659a9dbeeb1))
* **checklist:** add task to configure scheduled job for refreshing materialized views ([7ac05b8](https://github.com/humlab-sead/sead_authority_service/commit/7ac05b83f33af173aae0257acebd4332ae3cbc4c))
* **type:** add type hints for better clarity and type checking in various modules ([1bf08ef](https://github.com/humlab-sead/sead_authority_service/commit/1bf08ef113f3e35cab7b52477e0b933151f3a560))
* add type ignore for dispatcher instantiation and correct translation docstring ([2a47f51](https://github.com/humlab-sead/sead_authority_service/commit/2a47f5128ae71c18e52d6e380975b7ebd0b800a2))
* **normalizer:** add warning for missing remote columns in extra link processing ([31c2ed2](https://github.com/humlab-sead/sead_authority_service/commit/31c2ed2ff1dec519704161fc66d8e3283a2d0cc4))
* **query:** await fetch_all in fetch_by_alternate_identity method for proper async execution ([b775c3d](https://github.com/humlab-sead/sead_authority_service/commit/b775c3d9974e23993cb3d953a41b3d9031ee6c4e))
* clean up .gitignore by removing redundant output entries ([af35332](https://github.com/humlab-sead/sead_authority_service/commit/af353326208906f73e7800ae64e832cfd1ceb354))
* **normalizer:** clean up whitespace and improve formatting in foreign key validation ([f7c72d5](https://github.com/humlab-sead/sead_authority_service/commit/f7c72d5166d64fd2a7133b4c9307c46d6329fd03))
* **survey2excel:** configure logging before executing the workflow ([f65b89a](https://github.com/humlab-sead/sead_authority_service/commit/f65b89aabff2832fd0b30cac01ef1d135e9fe692))
* correct column count validation in ForeignKeyConstraintValidator ([b16a794](https://github.com/humlab-sead/sead_authority_service/commit/b16a794382b3c460f8d64088c955de0279626f13))
* **options:** correct database key to dbname in sead-options.yml ([f217a6e](https://github.com/humlab-sead/sead_authority_service/commit/f217a6e3635432c60e10eb90d30c5b309377f626))
* correct formatting of foreign_keys in test configurations and update registry initialization ([8c52781](https://github.com/humlab-sead/sead_authority_service/commit/8c527811325441da7d9cd9344b94ad46e29791c7))
* **sql:** Correct function language declaration for fuzzy_find_entity_type_candidates ([2b4bfee](https://github.com/humlab-sead/sead_authority_service/commit/2b4bfee0acc4b80e95b9a860e00cbf5be4880aba))
* **sql:** correct fuzzy_label_sql query to reference fuzzy_location function ([2df33f2](https://github.com/humlab-sead/sead_authority_service/commit/2df33f2984a2474586dfd9f737d30413c6130a1f))
* correct import statement and update setup_config_store function signature ([75b9035](https://github.com/humlab-sead/sead_authority_service/commit/75b903560f31910df72e123808b0f0606dfe396c))
* **router:** correct instantiation of ReconServiceManifest in meta function ([af4e77c](https://github.com/humlab-sead/sead_authority_service/commit/af4e77c8ad270362c4cdac81f9f26452f6159a6b))
* correct local_key value for feature_type in mappings.yml ([7b9e2b9](https://github.com/humlab-sead/sead_authority_service/commit/7b9e2b9d9710f205d062cc59e4b2fc910121dade))
* **unnest:** correct logic for handling value_vars presence in unnest function ([4bb878b](https://github.com/humlab-sead/sead_authority_service/commit/4bb878b59c40979399391e86ac68a49699f6ab6d))
* **mappings:** correct mapping file reference from mapping.yml to mappings.yml ([7a47600](https://github.com/humlab-sead/sead_authority_service/commit/7a47600df828f7d1396152aada48d8098969a253))
* **specifications:** correct return value for missing pending keys in ForeignKeyDataSpecification ([aea1cec](https://github.com/humlab-sead/sead_authority_service/commit/aea1cec251ac5e3dddba6e642a84d0e4c0169956))
* **feature_type:** correct SQL queries for fuzzy feature type and details retrieval ([03d8d9d](https://github.com/humlab-sead/sead_authority_service/commit/03d8d9d4c516655b6b15474981720892be0df029))
* correct syntax for YAML include directive and improve string handling in config loader ([2a3d5fe](https://github.com/humlab-sead/sead_authority_service/commit/2a3d5fe5b44a95300d3799c2e054601a37ac5da9))
* correct translation key from "translations" to "translation" in ArbodatSurveyNormalizer ([4a30d87](https://github.com/humlab-sead/sead_authority_service/commit/4a30d8789d471b340ec12ce66c7a05bb3d074942))
* delay drop duplicates if dependent on unnesting ([a5a6bd7](https://github.com/humlab-sead/sead_authority_service/commit/a5a6bd7f625892907578803e98fffc1a712c8bbc))
* **PostgresSqlLoader:** enhance database options handling in initialization ([be9d76a](https://github.com/humlab-sead/sead_authority_service/commit/be9d76a3b6dca57c86d186f27d85f4d6aed9d0eb))
* **validation:** enhance entity type check in search_lookup method to handle missing schema ([50b58ff](https://github.com/humlab-sead/sead_authority_service/commit/50b58ff7ddcaacbab777e76c29934a8b11bd837b))
* **validation:** enhance entity type check to handle empty schema in get_by_id method ([98ca64b](https://github.com/humlab-sead/sead_authority_service/commit/98ca64ba9b7e617e167820feb8ea13336ea68c75))
* **logging:** enhance log messages with entity context for better traceability ([1ab6253](https://github.com/humlab-sead/sead_authority_service/commit/1ab625305a27654ffa7460fbf394c80912ef6477))
* ensure append_configs is a list for consistent handling of union operations ([a89525d](https://github.com/humlab-sead/sead_authority_service/commit/a89525d1f4eda609583f0eba2095021ec0aa4afb))
* **connection:** ensure connection factory is correctly referenced and raise error if not configured ([9aa7f7c](https://github.com/humlab-sead/sead_authority_service/commit/9aa7f7c28f2066f9f2656499c4482dca69a13500))
* **router:** ensure id_base is a valid string in preview endpoint ([aa3e8e8](https://github.com/humlab-sead/sead_authority_service/commit/aa3e8e817ff14f6bc331b9b4a0584e49ff7a8374))
* **config:** ensure id_base resolves to an empty string instead of None in multiple modules ([dcd126c](https://github.com/humlab-sead/sead_authority_service/commit/dcd126c6b0e331cd1b6d8624946d84e050fa9ab9))
* **config:** ensure relative paths are resolved correctly in load directive ([b0ae5e5](https://github.com/humlab-sead/sead_authority_service/commit/b0ae5e5aafcef2e53792d65f671b2aecb9ad1ccf))
* **provider:** ensure response handling in OpenAIProvider's complete method is consistent ([82533e7](https://github.com/humlab-sead/sead_authority_service/commit/82533e701ae0b3b9c1c4104ed05f15ca049e26e1))
* faulty check if table is linked prevented links to be add ([10a8dff](https://github.com/humlab-sead/sead_authority_service/commit/10a8dffe5bbe2968c0039de25feed9192f6938eb))
* fixed Copilot complaints ([be365ce](https://github.com/humlab-sead/sead_authority_service/commit/be365ce1c448649dc68034ffc5eb52611e262f61))
* foreign key linking logic should be skipped if extra columns already exist ([f60f3c4](https://github.com/humlab-sead/sead_authority_service/commit/f60f3c4b938ac0e84186842c605aa48891f2d8ab))
* format code for better readability in TableConfig class ([38cdbe0](https://github.com/humlab-sead/sead_authority_service/commit/38cdbe0c90e56c474cf95d13c75e3fd16e8fe7c1))
* **normalizer:** improve docstring formatting and parameter clarity in load and extract_entity methods ([a47f462](https://github.com/humlab-sead/sead_authority_service/commit/a47f4624f665e2c30ed7743d01fb13b668e8e4b7))
* **normalizer:** improve entity linking by ensuring remote entity exists in configuration ([5de342c](https://github.com/humlab-sead/sead_authority_service/commit/5de342c81e38724ba8abb5a4c5f0f4b626ee5d96))
* **validation:** improve entity type handling in render_flyout_preview function ([72b7546](https://github.com/humlab-sead/sead_authority_service/commit/72b7546de31a5370ad3ba28bb05be2754490b509))
* **tests:** improve error message for missing id_vars in unnest tests ([80b8600](https://github.com/humlab-sead/sead_authority_service/commit/80b86004316850a20e244c54c35ccd587d9f2156))
* **normalizer:** improve foreign key validation and linking logic ([61038ce](https://github.com/humlab-sead/sead_authority_service/commit/61038ceaafc5c1f435aab3ebe311ebaa210fe04b))
* improve handling of missing columns in drop_empty_rows method ([662a8cd](https://github.com/humlab-sead/sead_authority_service/commit/662a8cd6dafb6a5a52adbabcb8438b46434166b4))
* **normalizer:** improve logging for unnesting process and add entity name context ([d808a48](https://github.com/humlab-sead/sead_authority_service/commit/d808a482ed638a5686fdca4d61035010a657b25f))
* **geonames:** improve proxy initialization logic in GeoNamesReconciliationStrategy ([6c464e7](https://github.com/humlab-sead/sead_authority_service/commit/6c464e7c1e96e399b551c9244ef25fa18db60363))
* **type:** improve type hints and formatting across multiple files ([e7b2f43](https://github.com/humlab-sead/sead_authority_service/commit/e7b2f434a06ddea3651084f162afdf47cd6646d2))
* include surrogate_id in error message for missing columns in get_subset function ([9e62f0d](https://github.com/humlab-sead/sead_authority_service/commit/9e62f0d558e8d83056126383054b0a21b0ce5ee2))
* include surrogate_id in warning message for missing columns in get_subset function ([9c9a318](https://github.com/humlab-sead/sead_authority_service/commit/9c9a318893e459aa4b41f34c09035c1830a6c895))
* **workflow:** make workflow function asynchronous to support await for normalization ([544632a](https://github.com/humlab-sead/sead_authority_service/commit/544632a430ff061a9c52a425b9792b9ba755ae9f))
* **normalizer:** optimize local DataFrame handling during entity linking ([5f3c7ca](https://github.com/humlab-sead/sead_authority_service/commit/5f3c7ca84809ee4d99230ce4c0a01ae5c1576765))
* **logging:** refactor logging setup to improve message deduplication and configuration ([1f383fa](https://github.com/humlab-sead/sead_authority_service/commit/1f383fa92f4d267e26ed988c3a198bce35b56593))
* **tests:** remove active field from Candidate and SearchLookupResult assertions ([76bf09d](https://github.com/humlab-sead/sead_authority_service/commit/76bf09d82640f0ae8b2a44859f77bc77746df654))
* **PostgresSqlLoader:** remove async from read_sql method for synchronous execution ([edf4851](https://github.com/humlab-sead/sead_authority_service/commit/edf48513cf6ed4135afbc0b1bf08e38f8aa79ee2))
* **config:** remove env_prefix from ConfigFactory load method in SubConfigResolver ([1936ec9](https://github.com/humlab-sead/sead_authority_service/commit/1936ec9d417013cc5803df0ec50e2570cea4cda4))
* remove trailing whitespace in TableConfig class ([528351e](https://github.com/humlab-sead/sead_authority_service/commit/528351ef123c725029fa95e9072b20eda8edcb13))
* **normalize:** remove unnecessary blank line in normalize method ([230aea5](https://github.com/humlab-sead/sead_authority_service/commit/230aea577edb3e77ba4d0c1fbec0049e45305f45))
* remove unnecessary blank lines for improved code clarity ([416543f](https://github.com/humlab-sead/sead_authority_service/commit/416543ff725d836ea96eb7015303303ba7335d3e))
* **resources:** remove unnecessary TODO comment in languages assignment ([3eec24d](https://github.com/humlab-sead/sead_authority_service/commit/3eec24d842f9b8be60bf6559e956f55745f30ee8))
* remove unnecessary whitespace in drop_empty_rows function ([11db559](https://github.com/humlab-sead/sead_authority_service/commit/11db559f4f91c64077671f61b477a81a5ac09a69))
* **import:** remove unused imports and clean up code in openai and translation modules ([a818d96](https://github.com/humlab-sead/sead_authority_service/commit/a818d96e4a77dc3c5ad7dfa8d65312df165e5a87))
* remove unused imports in openai provider and reorganize test imports ([8527124](https://github.com/humlab-sead/sead_authority_service/commit/852712428f6b409e95068f445f0afe5397f6c1bf))
* rename columns2 to keys_and_columns for clarity and update references ([80400e2](https://github.com/humlab-sead/sead_authority_service/commit/80400e214fc3d2c880f394f88f288df300f06d46))
* **contact:** rename value_name from 'location_name' to 'contact_name' for clarity ([20c631f](https://github.com/humlab-sead/sead_authority_service/commit/20c631f1956a6403abfc366eb72bc71c0b869353))
* reorder import statements for clarity ([0328725](https://github.com/humlab-sead/sead_authority_service/commit/03287250c89aaf3a41413cfe4adcb6132133f331))
* reorder imports and clean up whitespace in database_loaders, normalizer, and survey2excel modules ([0a0dbb2](https://github.com/humlab-sead/sead_authority_service/commit/0a0dbb2a2cd23995cd293e8bdc4c2fd9a218d474))
* reset index after dropping duplicates in SubsetService methods ([8ab36d2](https://github.com/humlab-sead/sead_authority_service/commit/8ab36d23346660178a6032f31cdf7bf7fcf01103))
* set default value for opts parameter in configure_logging function ([096184b](https://github.com/humlab-sead/sead_authority_service/commit/096184b52e9f929c80c7ca1e5728a8c287a3e808))
* **load:** simplify docstring for load method ([4363e27](https://github.com/humlab-sead/sead_authority_service/commit/4363e27c3ff413578781295e6230ab1d57aaf3eb))
* **utility:** specify type for rename_map in get_subset function ([2a677a7](https://github.com/humlab-sead/sead_authority_service/commit/2a677a7d30008ae41abd7701094c600e36ae4ff5))
* **query:** suppress type checking for cursor execution in fetch_all method ([51467f5](https://github.com/humlab-sead/sead_authority_service/commit/51467f5d968e3ee5449885d6d89d6036da2f7c38))
* update .gitignore to match output file patterns ([9b06013](https://github.com/humlab-sead/sead_authority_service/commit/9b06013891a3eb025af4407e9be0d03ae1e9c78d))
* **tests:** update connection setup in search lookup integration test ([401bbca](https://github.com/humlab-sead/sead_authority_service/commit/401bbca7187e2fcfb3771fd6664ca8b719f928ec))
* **type:** update constructor type hint for LocationReconciliationStrategy to use StrategySpecification ([347f7c6](https://github.com/humlab-sead/sead_authority_service/commit/347f7c601c6d009a7a3a4d61586e25393ca7371d))
* **type:** update constructor type hint for SamplingContextReconciliationStrategy to support optional specification ([c3eaa2e](https://github.com/humlab-sead/sead_authority_service/commit/c3eaa2ec7ce7ebfcfa167cef6990e0e864d59323))
* **yaml:** update dependencies for sample_type and sample_group entities ([4441e85](https://github.com/humlab-sead/sead_authority_service/commit/4441e857d61602cf6ecf926af6c60bf996062a35))
* update dependencies to use sets for improved clarity and performance ([919305d](https://github.com/humlab-sead/sead_authority_service/commit/919305d4fac7da2f08f11d23c4d44fb023cb5dec))
* update drop_duplicates for location entity to specify keys ([37202ff](https://github.com/humlab-sead/sead_authority_service/commit/37202ff56709a75ef960a0ae6ea27e76dbed8c9e))
* **tests:** update error messages for missing keys in ForeignKeyConfig tests ([a881cc4](https://github.com/humlab-sead/sead_authority_service/commit/a881cc4faf42a0e85f40480507392c126e670a3e))
* **query:** update fetch_one method to use row_factories for cursor execution ([f22bd19](https://github.com/humlab-sead/sead_authority_service/commit/f22bd19a1846fa821bcc77a01d41d82f725f17a8))
* **config:** update fixed data type to sql for relevant entities ([2eac297](https://github.com/humlab-sead/sead_authority_service/commit/2eac2972ea68b2c8198bf34bef45c9dbd0ab421a))
* Update fuzzy_label_sql to fuzzy_find_sql for consistency and correct SQL operator ([72649bd](https://github.com/humlab-sead/sead_authority_service/commit/72649bd3821396f07781792359867215f73fced4))
* update get_display_name method to return key if display_name is not present in specification ([90e6744](https://github.com/humlab-sead/sead_authority_service/commit/90e67445309d18163237345682eefe66857bd138))
* update id_vars in arbodat.yml for correct unnesting of contact types ([fd178fc](https://github.com/humlab-sead/sead_authority_service/commit/fd178fceee1c02a472fdb3ce6a8161f417eda1fd))
* update id_vars in contact_type unnesting and enable drop_duplicates ([bd4a98a](https://github.com/humlab-sead/sead_authority_service/commit/bd4a98adb3a458086591cd89b9f022a2ad8ef271))
* update import statement for config model in normalizer.py ([4cfd134](https://github.com/humlab-sead/sead_authority_service/commit/4cfd13474e940af4939506f71ac5bbeecd48ef29))
* **docs:** update relative links in copilot instructions for consistency ([f128f09](https://github.com/humlab-sead/sead_authority_service/commit/f128f0975d5b8cf8d0f4f5bc700e3cc58aaa4231))
* update site_natural_region keys and columns for proper configuration ([cbb1253](https://github.com/humlab-sead/sead_authority_service/commit/cbb12535edb5d8b17a3a2106b9181a840d05c402))
* **tests:** update sleep method to asyncio.run for proper execution in test_csv_workflow ([d998fc2](https://github.com/humlab-sead/sead_authority_service/commit/d998fc2a2a11ed749ddbb953ebf4088a63c84727))
* **yaml:** update taxa surrogate_id and add extra_columns for improved data handling ([6557b56](https://github.com/humlab-sead/sead_authority_service/commit/6557b56e9066c5bb92e204f0dbf7d5777436b6d1))
* update test_unnest_entity to use correct DataFrame variable and patch path ([f476a55](https://github.com/humlab-sead/sead_authority_service/commit/f476a55e01e9f1be8180a47e131ce112190b72ca))
* **tests:** update translate flag to false in workflow test ([4c00547](https://github.com/humlab-sead/sead_authority_service/commit/4c00547b3665db3bd57debfcc0a39489b8f5015b))
* **type:** update type hint for ProviderRegistry items to use Type[LLMProvider] for better clarity ([1b6a071](https://github.com/humlab-sead/sead_authority_service/commit/1b6a071b7c58b7868da48047bfe9cbbfad47388b))
* update type hint for singleton instance in ConfigStore ([4d62979](https://github.com/humlab-sead/sead_authority_service/commit/4d6297960ef0c0ac1f789d40e51470ae9ffe47c6))
* update type hints and clean up code across multiple files ([8457856](https://github.com/humlab-sead/sead_authority_service/commit/8457856065f9b8105b4c43bf447c2e9b69ace408))
* **type:** update type hints for reconciliation strategies and query proxies ([86c4be5](https://github.com/humlab-sead/sead_authority_service/commit/86c4be5612f3d41b0f4e190f404578286342cc88))
* **type:** update type hints for strategies and property settings for better clarity and type checking ([c1c87fb](https://github.com/humlab-sead/sead_authority_service/commit/c1c87fb99f2c9057233ec984c1ef2ac18f93f0af))
* **type:** update type hints to support optional values in various strategies ([1ddd630](https://github.com/humlab-sead/sead_authority_service/commit/1ddd630612f720b2e6bf5c38decb9d92efae6436))
* **type:** update type hints to use default values for various fields in configuration and model classes ([07f5e7c](https://github.com/humlab-sead/sead_authority_service/commit/07f5e7c75f4d4616384ef34973970f91c79df0ed))
* update unnesting parameters and drop_duplicates for location entity ([9e299ab](https://github.com/humlab-sead/sead_authority_service/commit/9e299ab0d87e50ff8fa370cb09d2b5cfd9eb3f96))


### Features

* add .mdb files to .gitignore for improved file management ([ac5e280](https://github.com/humlab-sead/sead_authority_service/commit/ac5e280945d4d36dd3155bb8515db521c3371477))
* **contact:** add 'BotBest' to keys and columns for enhanced contact data ([183a5d5](https://github.com/humlab-sead/sead_authority_service/commit/183a5d5396bb6fe187d03de1018a9c79d93af0bb))
* **config:** add 'cross' join option and enhance validation for foreign key configuration ([9f0b471](https://github.com/humlab-sead/sead_authority_service/commit/9f0b471af5f87b6fa7119b76d52e38b3592eec83))
* **config:** add 'how' parameter to ForeignKeyConfig for join type specification ([8edce18](https://github.com/humlab-sead/sead_authority_service/commit/8edce18817c0eda8936fee747c1c4ead3a6d0e1f))
* **docs:** add AI coding agent instructions for project overview and workflows ([b3504d3](https://github.com/humlab-sead/sead_authority_service/commit/b3504d3fa50df6b4ae31005a225fb179c598e728))
* **docs:** add AI coding agent instructions for project overview and workflows ([27c9480](https://github.com/humlab-sead/sead_authority_service/commit/27c9480f3b1749bdaf3a4bde6e40c6e010932f2b))
* add append configuration support in TableConfig for union operations ([a06233a](https://github.com/humlab-sead/sead_authority_service/commit/a06233a1a8453dfdf14fda2016d9184e0da29ee3))
* add AppendConfigurationSpecification for validating append configurations ([c7592d7](https://github.com/humlab-sead/sead_authority_service/commit/c7592d70c712ce5837092fa9996f7bfb4de7739d))
* add arbodat-normalize target to Makefile for data normalization ([d1adecc](https://github.com/humlab-sead/sead_authority_service/commit/d1adecc16b81e5d973c0bcec84b8e38c865c93c4))
* Add authority schema with functions and procedures for embeddings ([bc7c404](https://github.com/humlab-sead/sead_authority_service/commit/bc7c404a85601f23236f3e801a1a7b83fa47792c))
* add bibliographic reference embeddings table and semantic search functions ([280b69b](https://github.com/humlab-sead/sead_authority_service/commit/280b69b02c06829b84b35efc3fe2633220c715a6))
* add click dependency for improved command-line interface support ([7521709](https://github.com/humlab-sead/sead_authority_service/commit/752170920dd12d42a2b9e22deecde40fef69959c))
* add column name validation and filtering options to configuration documentation ([86499c9](https://github.com/humlab-sead/sead_authority_service/commit/86499c9fcef9ba918d594561eaf355e05416b750))
* **docs:** add comprehensive configuration file reference for YAML normalization ([1a18ce2](https://github.com/humlab-sead/sead_authority_service/commit/1a18ce2ea989e42e35c8e1e12f418bb68eb17511))
* **docs:** add comprehensive documentation for Sub-Configuration feature ([c5c66c0](https://github.com/humlab-sead/sead_authority_service/commit/c5c66c05684d8a5cc3896fb4029f665028759ed1))
* add comprehensive integration tests for append feature in normalization pipeline ([d37751b](https://github.com/humlab-sead/sead_authority_service/commit/d37751b41b773158237372b6ed6f700e686d360b))
* **tests:** add comprehensive tests for configuration provider, resolver, setup, and utility functions ([e43db94](https://github.com/humlab-sead/sead_authority_service/commit/e43db943bc63a126bf5ac86958d5e3632d7e59dd))
* add comprehensive tests for replace_references utility function ([9a1a10e](https://github.com/humlab-sead/sead_authority_service/commit/9a1a10e9eea4b6e41ffbc70808ef5f6d550a3359))
* **tests:** Add comprehensive tests for SEAD MCP Server implementation ([5cb3314](https://github.com/humlab-sead/sead_authority_service/commit/5cb3314934e462ec069015d0b7379c8fbb5f929b))
* **tests:** add comprehensive unit tests for arbodat normalizer classes ([c5cb482](https://github.com/humlab-sead/sead_authority_service/commit/c5cb4822869182ad7528df3c9d61f37bcf6aeada))
* **tests:** add comprehensive unit tests for arbodat utility functions ([863878f](https://github.com/humlab-sead/sead_authority_service/commit/863878f5851c7517517c03480b528409167d0df2))
* add configuration classes for unnesting and database tables ([3587d6b](https://github.com/humlab-sead/sead_authority_service/commit/3587d6b0c1ab1eefe5cdb18e42dfc6e9ce6c9dd9))
* add configuration classes for unnesting and foreign key handling in database tables ([4c264c4](https://github.com/humlab-sead/sead_authority_service/commit/4c264c4ee90a1e10acd99d33c800602982fb1d4f))
* add configuration file that reads data from Arbodat database instead of survey report ([642fe77](https://github.com/humlab-sead/sead_authority_service/commit/642fe77d65544dbbce4d3e9a3352207d4d2fafe2))
* add configuration files for options, entities, and prompts ([8ef9afb](https://github.com/humlab-sead/sead_authority_service/commit/8ef9afbad7894942849e1e2a397547c2d4051d0c))
* **validation:** add configuration validation specifications and validation script ([b6d1059](https://github.com/humlab-sead/sead_authority_service/commit/b6d10593dfa204198644e507bc9746393cd5d8a4))
* add contact_type entity with predefined values and update contact dependencies ([978204c](https://github.com/humlab-sead/sead_authority_service/commit/978204c3bba3685a5f1284da4b7ffcb4e48e0fed))
* add CSV and Excel modes to survey2excel.py in Makefile ([430e1b0](https://github.com/humlab-sead/sead_authority_service/commit/430e1b01c1014deccfe2fce49e52cd421b13395a))
* add data type embeddings table and semantic search functions ([3d369bb](https://github.com/humlab-sead/sead_authority_service/commit/3d369bb8f96191e6cd253b4838555f4b1b20f1a9))
* **config:** add data_columns property to TableConfig for improved column management ([20be387](https://github.com/humlab-sead/sead_authority_service/commit/20be387b00f39b2e133a43a15a23cc1eb155b26b))
* **dataset:** add dataset_contact entity with dependencies and configurations ([40dd703](https://github.com/humlab-sead/sead_authority_service/commit/40dd703d2b126ec42c37bbe12d49a57fdeced5c0))
* **makefile:** add dead-code target to run vulture for dead code detection ([9018a13](https://github.com/humlab-sead/sead_authority_service/commit/9018a135f94c8282e0572211f9bb0790c0922ccf))
* add detailed docstring to ForeignKeyConfig initializer ([13bdcdd](https://github.com/humlab-sead/sead_authority_service/commit/13bdcdd1fbd97b928bf29cf1abf1aa045f643878))
* Add Dockerfile for pgai setup with dependencies and sead_change_control integration ([025bf08](https://github.com/humlab-sead/sead_authority_service/commit/025bf0807664414051788e2f3a2c9d60b82d1c9e))
* add documentation for embedding dimension selection and rationale ([4026f70](https://github.com/humlab-sead/sead_authority_service/commit/4026f708a5a39a728147f3071da9928822f91b59))
* add documentation for foreign key constraints and provide example configurations ([2101ac2](https://github.com/humlab-sead/sead_authority_service/commit/2101ac20582df134a76dfe6c3d45da1e64d2b629))
* add documentation for list operations in configuration include directives ([0223c3d](https://github.com/humlab-sead/sead_authority_service/commit/0223c3d7f5862dd2f19616e2f5441b622ae043c5))
* **entities:** add drop_duplicates option for entity processing ([54e55a6](https://github.com/humlab-sead/sead_authority_service/commit/54e55a6fe5d807f153e55e721aa0103d7e4955c1))
* add drop_empty_rows functionality to ArbodatSurveyNormalizer for improved data handling ([1195142](https://github.com/humlab-sead/sead_authority_service/commit/119514240a13077724d04fb77413aba7738fd7dc))
* **utility:** add drop_empty_rows option to get_subset for improved data filtering ([a0fe33f](https://github.com/humlab-sead/sead_authority_service/commit/a0fe33f70a7de34f61826cd53081ebb9f1f263c2))
* **config:** add drop_empty_rows property to TableConfig for improved data handling ([e2cd14c](https://github.com/humlab-sead/sead_authority_service/commit/e2cd14cdf3e051f39319665341d2c67c53e3b2b5))
* **mcp:** Add embedded MCP server implementation and quick start guide ([f5fb83e](https://github.com/humlab-sead/sead_authority_service/commit/f5fb83e566a123ebf79d5c9ad3d98506a78ad4b2))
* add enhancement suggestions for entity definitions and extra_columns support ([6852b4b](https://github.com/humlab-sead/sead_authority_service/commit/6852b4b1cb0cd110470c6a0bf37e8bdec35993ff))
* **yml:** add extra_columns and drop_empty_rows options for improved data handling ([4153d26](https://github.com/humlab-sead/sead_authority_service/commit/4153d2635e17450e3e596d4f68c30625c4c02704))
* **arbodat:** add feature_property_type and feature_property entities with dependencies and configurations ([01bf5c4](https://github.com/humlab-sead/sead_authority_service/commit/01bf5c4fc792577b72a75bc147c1307a98f110dc))
* add filter application functionality to TableConfig and implement ExistsInFilter class ([d58de07](https://github.com/humlab-sead/sead_authority_service/commit/d58de0756c3a145a2de010f6d46451225bc3884c))
* add fixed data entity handling in normalizer, add sample property as fixed data ([57d58a5](https://github.com/humlab-sead/sead_authority_service/commit/57d58a598803a8f7c48fe5d1eb6006fa6c581af7))
* **loaders:** add fixed data loader, and sql loader, and move logic from "create_fixed.py to classes FixedLoader and SqlLoader based on DataLoader interface ([46e3fc7](https://github.com/humlab-sead/sead_authority_service/commit/46e3fc70dd45b9b4f1ef595a01f296b657dbbbf4))
* **loaders:** add FixedLoader and DataLoader interface for data loading ([99c0561](https://github.com/humlab-sead/sead_authority_service/commit/99c05612274df104667e2e092881beafc4112f73))
* **docs:** add foreign key constraints documentation and examples ([e3f6eda](https://github.com/humlab-sead/sead_authority_service/commit/e3f6edaa6440f133d4c7494c909ed7a571f8fb81))
* add get_columns method to TableConfig for flexible column retrieval ([7c21564](https://github.com/humlab-sead/sead_authority_service/commit/7c21564c2c3e939607820dd3fa3b1533bca82553))
* add immutable unaccent function for text processing ([58c2f71](https://github.com/humlab-sead/sead_authority_service/commit/58c2f719562bfc1cadfb99c06329f980f773d6bf))
* **rag_hybrid:** add initial implementation of rag_hybrid strategy ([6a7e8cf](https://github.com/humlab-sead/sead_authority_service/commit/6a7e8cf570c2eed84db725a04c6b4db57ed988e0))
* Add initial implementation of the __int__.py script ([ed37713](https://github.com/humlab-sead/sead_authority_service/commit/ed37713b82eaaca0582c06fc5599612c2e0e2898))
* **sql:** Add initial installation script for database setup ([8c7d9fa](https://github.com/humlab-sead/sead_authority_service/commit/8c7d9fa9c19d706a02467187e921524cf79c766a))
* **mapping:** add initial mapping configuration for taxa, location_type, and method ([a671cf0](https://github.com/humlab-sead/sead_authority_service/commit/a671cf0b2d3945247e6a090dce57e1cc530c9c1c))
* **mappings:** add initial mappings for taxa, feature types, locations, and methods ([aee84de](https://github.com/humlab-sead/sead_authority_service/commit/aee84de2f1170f02774e209aee268faf46d67984))
* add initial table shapes data for entities and their dimensions ([0488279](https://github.com/humlab-sead/sead_authority_service/commit/0488279bd84bce6fe31f5be78c2b7cbdf9613e0b))
* add initial test file for arbodat module ([caaa5d7](https://github.com/humlab-sead/sead_authority_service/commit/caaa5d75af98cd686999ceebae98ba9b52c3f2e6))
* **sql:** Add installation script for SEAD Authority Service database ([ca5a583](https://github.com/humlab-sead/sead_authority_service/commit/ca5a58346a4c66c02d6d4f3b039f515bedb092fe))
* add is_drop_duplicate_dependent_on_unnesting method to TableConfig for improved logic ([2b0441f](https://github.com/humlab-sead/sead_authority_service/commit/2b0441f4f5a5195b435db45d7295184c8f4bf00e))
* **dependencies:** add jaydebeapi and jpype1 to project dependencies ([21a9ddf](https://github.com/humlab-sead/sead_authority_service/commit/21a9ddf2bc84f3a65a13ad00706c7f3953996cc9))
* add jpype import for enhanced database loader functionality ([bd613df](https://github.com/humlab-sead/sead_authority_service/commit/bd613df4834d4f517eb960e0b855ed4be8ae6e23))
* add JSON import for enhanced data processing in workflow ([66354b0](https://github.com/humlab-sead/sead_authority_service/commit/66354b01eccfdc56d5095cdb68c1de971e2bc132))
* **candidate:** add language field to Candidate model and initialize language in MCPTools ([8326a97](https://github.com/humlab-sead/sead_authority_service/commit/8326a97fe99e3eefeae511d0a6b233cf420de64a))
* Add launch configuration for Python debugging and integration tests ([531820d](https://github.com/humlab-sead/sead_authority_service/commit/531820d9f41f476e64d98d7d8358bb314f86280f))
* add load_shape_file function to read shape data from a file ([e98952c](https://github.com/humlab-sead/sead_authority_service/commit/e98952c3a542bdfd0328b94baf53a726b0ac2e4b))
* add location embeddings table and semantic search functions ([51ee088](https://github.com/humlab-sead/sead_authority_service/commit/51ee0889537bead3d3e1964ce4974259e17590cf))
* add location_type entity with fixed type and predefined values ([4803d1e](https://github.com/humlab-sead/sead_authority_service/commit/4803d1e64eb8bb4b1ed6240028a63c39a8f5cf08))
* add logging of table shapes to TSV after normalization ([a42ae21](https://github.com/humlab-sead/sead_authority_service/commit/a42ae2192b3c57ec2be3f321263bd400bf1e3c02))
* add logging setup for test sessions with DEBUG level ([7e8b8db](https://github.com/humlab-sead/sead_authority_service/commit/7e8b8db2f29f875fefa95639735016cf23a55a55))
* **yml:** Add method and method_rag configuration files with SQL queries and properties ([f39f24e](https://github.com/humlab-sead/sead_authority_service/commit/f39f24e6b063cfd3badec0fa662818dbd57408a2))
* add method embeddings table and semantic search functions ([06caaba](https://github.com/humlab-sead/sead_authority_service/commit/06caabac894cdb4b191b503b4ed82e3cc9b69861))
* **method:** add method entity with local and remote keys for improved data processing ([ac28b58](https://github.com/humlab-sead/sead_authority_service/commit/ac28b587441d8c0ebd0ae18bdf2349749619a54d))
* **config:** add method to add system_id column and clear surrogate_id in TableConfig ([efbdc42](https://github.com/humlab-sead/sead_authority_service/commit/efbdc429f45bc947b45568fa7373be81b04cffc8))
* **normalizer:** add method to include system_id column in data normalization ([62a9265](https://github.com/humlab-sead/sead_authority_service/commit/62a926597ac3783cad2631f449b60017ffa72ed7))
* add method to move primary and foreign key columns to the front of dataframes for improved readability ([45261d7](https://github.com/humlab-sead/sead_authority_service/commit/45261d764b0c46d0db31ef9b9ffe5f289a80bdbb))
* add new resource definitions for bibliographic references, countries, data types, dimensions, feature types, geonames, locations, sampling contexts, sites, and taxon ([211489b](https://github.com/humlab-sead/sead_authority_service/commit/211489b476ae5f5519a09b26eb7eb1966a00867e))
* Add normalize_text function for text normalization and load_resource_yaml function for loading YAML resources ([33f28cf](https://github.com/humlab-sead/sead_authority_service/commit/33f28cf5753d25de5ab660734baeaadb81a9c685))
* add openpyxl dependency for Excel file handling ([957b7c3](https://github.com/humlab-sead/sead_authority_service/commit/957b7c3574fe7f76b6a3fb37a7297da367d1df83))
* add option to only check for same length when appending/loading data ([097b870](https://github.com/humlab-sead/sead_authority_service/commit/097b870fceb5449167e074fe6d3dd4fd1dd45175))
* add pgFormatter configuration and default SQL formatter ([d52bdbc](https://github.com/humlab-sead/sead_authority_service/commit/d52bdbcc1aac9907e9250d22e8028f0d7aad046b))
* add pgFormatter configuration file for SQL formatting standards ([42b569a](https://github.com/humlab-sead/sead_authority_service/commit/42b569ae287e8f49adda556e694d5cf3d8563b32))
* Add procedures for refreshing materialized views in the authority schema ([e246fc8](https://github.com/humlab-sead/sead_authority_service/commit/e246fc861e08a8db9435a4a828d961803bf106c8))
* add pytest-cov for test coverage reporting ([471c07f](https://github.com/humlab-sead/sead_authority_service/commit/471c07ffbfdab91378ccb8f00d1f9f9708774c20))
* add record type embeddings table and semantic search functions ([1c4674b](https://github.com/humlab-sead/sead_authority_service/commit/1c4674be07dc5f8fe8232ab9ce2bad8cc38b1870))
* add regression shape validation to workflow and update tests ([f5666a5](https://github.com/humlab-sead/sead_authority_service/commit/f5666a5527987627c07b10892cd048c996e62c21))
* add remain_type and remain_type_group entities, update dependencies and foreign keys in config ([061fdfa](https://github.com/humlab-sead/sead_authority_service/commit/061fdfa0894ffec393a7af2fbd671e2ac3cdbc4c))
* add replace_references function for internal reference resolution in configuration ([1953293](https://github.com/humlab-sead/sead_authority_service/commit/195329365dcea221ef413d8b6ee9ed6424eb61ff))
* add resolve_specification function to handle specification resolution ([fc3cca7](https://github.com/humlab-sead/sead_authority_service/commit/fc3cca755f4818562233d83270e4bd0d0de6d89d))
* add schema generation targets for ArchBotDaten and ArchBotStrukDat ([ba9bef3](https://github.com/humlab-sead/sead_authority_service/commit/ba9bef38794b212b8ca1bcdeffe9dd48ffb9a0eb))
* Add schema generation targets to Makefile ([fca7d7d](https://github.com/humlab-sead/sead_authority_service/commit/fca7d7db870bed230d0d0c43cd5816591b367f7f))
* **install:** add script to install UCanAccess package ([958d000](https://github.com/humlab-sead/sead_authority_service/commit/958d00001f9dd23c3e70ebc3988bc504734dd1f4))
* **input:** add sead and arbodat options configuration files ([c3abc63](https://github.com/humlab-sead/sead_authority_service/commit/c3abc63981bbe99f42428e4fb57a3d5f1f7f04c2))
* add separate natural region and sub-region entities ([793ba44](https://github.com/humlab-sead/sead_authority_service/commit/793ba4456c30a18c834a532a0282ee51750eb628))
* **sql:** Add singularize_en function for English word singularization ([b1cebcb](https://github.com/humlab-sead/sead_authority_service/commit/b1cebcbdeb1849ba6fb2431e14db1c35db9c89b8))
* **fixed:** add SQL query handling for fixed data entities and improve database URI creation ([837b3ee](https://github.com/humlab-sead/sead_authority_service/commit/837b3ee7827bc1e5f38e335c383ed8acec634304))
* **config:** add support for environment variables file in setup_config_store ([73a2cff](https://github.com/humlab-sead/sead_authority_service/commit/73a2cffcb8e8467a2353d122c519cb3a8915eac9))
* Add support for loading CSV/TSV data using [@load](https://github.com/load) directive in configuration ([6bb6c32](https://github.com/humlab-sead/sead_authority_service/commit/6bb6c32f4b14f07a1d4469c3cd996bb754d35f5e))
* add surrogate ID handling in ArbodatSurveyNormalizer and clean up foreign key options in tests ([32bf7f3](https://github.com/humlab-sead/sead_authority_service/commit/32bf7f35352a3fe3ded89c83abc462272937f2ee))
* **yaml:** add surrogate_id for site_location entity ([6223da8](https://github.com/humlab-sead/sead_authority_service/commit/6223da869074e9db2c920cdbb2c2bd516b6fb7f8))
* **sql:** Add table_name_to_entity_name function for converting table names to entity names ([e165eaa](https://github.com/humlab-sead/sead_authority_service/commit/e165eaa3c035c5df73d4d1616a0a63e514365014))
* add taxa synonym embeddings table and hybrid semantic search functions ([44b0afc](https://github.com/humlab-sead/sead_authority_service/commit/44b0afc526bb815611bce2047875b0a585f632d3))
* add taxa tree author embeddings table and semantic search functions ([65964cb](https://github.com/humlab-sead/sead_authority_service/commit/65964cbdc4769df951caa4581888f99a3b2630ab))
* add taxa tree family embeddings table and semantic search functions ([fa89eeb](https://github.com/humlab-sead/sead_authority_service/commit/fa89eeb8bda38d20d9ddbd0f417d07c3b2f4a2e1))
* add taxa tree genus embeddings table and semantic search functions ([622a494](https://github.com/humlab-sead/sead_authority_service/commit/622a494dbca3ddd7350a123fb1b0b0df346c2836))
* add taxa tree master embeddings table and semantic search functions ([0e0cbc9](https://github.com/humlab-sead/sead_authority_service/commit/0e0cbc9f484deefb9ed64c059fa7dbb6396cda49))
* add taxa tree order embeddings table and semantic search functions ([26cc49f](https://github.com/humlab-sead/sead_authority_service/commit/26cc49f4ff7ef4c13b6bcb103ffe39ac62cef19a))
* add taxonomic order embeddings table and hybrid semantic search functions ([e208a0b](https://github.com/humlab-sead/sead_authority_service/commit/e208a0bdd3123475a20becdf7710b956a0e53988))
* add taxonomic order system embeddings table and semantic search functions ([b5f45ea](https://github.com/humlab-sead/sead_authority_service/commit/b5f45ea974b266ca03ddae5b90918365a300ae6a))
* add test for accessing database CSV workflow with shape validation ([eabe869](https://github.com/humlab-sead/sead_authority_service/commit/eabe869a379c2ed24012fc2ff189656f126c74c2))
* **tables:** add tests for get_sorted_columns and reorder_columns methods ([120e1ee](https://github.com/humlab-sead/sead_authority_service/commit/120e1eeb58a5febb3cd7a80a39815ef662c6903f))
* add tests for UCanAccessSqlLoader functionality ([193b44e](https://github.com/humlab-sead/sead_authority_service/commit/193b44e420cc89e7de1993b9a3c1a1e3e0d13107))
* add union/concatenation configuration options to enhance data processing capabilities ([8a7d206](https://github.com/humlab-sead/sead_authority_service/commit/8a7d206909b824e14d896917fc9cac30716c4657))
* **tests:** add unit tests for fixed and unnest modules ([9542786](https://github.com/humlab-sead/sead_authority_service/commit/9542786b8fbf3c1c21948cf82606a3f8556cd6d7))
* **tests:** add unit tests for site reconciliation strategy and refactor strategy tests ([acf9715](https://github.com/humlab-sead/sead_authority_service/commit/acf9715d42bfcb9cd5b877da141dbf9cac5177b2))
* **dependencies:** add vulture for dead code detection and update authority-service version ([7424f20](https://github.com/humlab-sead/sead_authority_service/commit/7424f20df4bba3b70cb0e2e8b3190090a6b16e62))
* add YAML formatting configuration to improve code readability ([4746160](https://github.com/humlab-sead/sead_authority_service/commit/4746160ea8a54d45f91ebccfb09a3e5bd6444874))
* add YAML schema configuration for improved validation ([65833a3](https://github.com/humlab-sead/sead_authority_service/commit/65833a3b9223e14ab713320674111eb8c2f80918))
* **tests:** aorganized test files ([98ca2d0](https://github.com/humlab-sead/sead_authority_service/commit/98ca2d0328e21ad6eb455e742ce381afafcc1cb0))
* arbodat processing script ([7ba42b1](https://github.com/humlab-sead/sead_authority_service/commit/7ba42b15ef0f514b5a8ca73f4ab9ef20d7414956))
* create authority schema and functions for text processing ([43a9a21](https://github.com/humlab-sead/sead_authority_service/commit/43a9a21bfa6d4cc23781b22e223c207ecb2ec9bb))
* **install:** create temp_install_all.sql for streamlined database installation ([74d4d36](https://github.com/humlab-sead/sead_authority_service/commit/74d4d3672decf00d16902e563a8d513e42d8b49d))
* **arbodat:** enhance arbodat-normalize command with verbose mode and output format options ([6d50db5](https://github.com/humlab-sead/sead_authority_service/commit/6d50db5ccb34c94f71f3af869a6f34434c5c4206))
* enhance arbodat.yml with new entities and improved structure for abundance properties and cultural groups ([a9c8363](https://github.com/humlab-sead/sead_authority_service/commit/a9c8363241f20939443e72a1cab1e1897321d7ed))
* enhance arbodat.yml with new entity definitions and normalization improvements ([551f857](https://github.com/humlab-sead/sead_authority_service/commit/551f85758202d4ca19d1f346aa6e2ca462c9989a))
* enhance ArbodatSurveyNormalizer to process multiple sub-tables and apply deduplication ([416d108](https://github.com/humlab-sead/sead_authority_service/commit/416d108675567e00f085e4290fc7f99e434d2878))
* enhance ArbodatSurveyNormalizer to support extra columns in linking and improve column ordering ([03a7153](https://github.com/humlab-sead/sead_authority_service/commit/03a71533a694d05e829ed54b731e77f0c40950d4))
* enhance authority schema with location and feature type views and fuzzy search functions ([dbd1ee4](https://github.com/humlab-sead/sead_authority_service/commit/dbd1ee44e87d933263dab87a498bc5b3a58984af))
* Enhance authority schema with snake_case to Title Case function and entity definitions ([e4c1ae0](https://github.com/humlab-sead/sead_authority_service/commit/e4c1ae0d57685818ecfe0ce493223201ebef0ddd))
* enhance configuration for entities with additional keys, columns, and foreign key relationships ([82c16b5](https://github.com/humlab-sead/sead_authority_service/commit/82c16b533186f7a98336765e92c2c4bd129c49f9))
* enhance configuration management with save, load, and clone methods ([1c6b70a](https://github.com/humlab-sead/sead_authority_service/commit/1c6b70afaa32e7b9a5f7c62eaf6a418281fa3df5))
* enhance configuration validation and add comprehensive tests for arbodat utility classes ([52e7528](https://github.com/humlab-sead/sead_authority_service/commit/52e752846c3e14873834e5dafd35016647599f6c))
* enhance create_append_config method for improved configuration merging ([2616b0b](https://github.com/humlab-sead/sead_authority_service/commit/2616b0b9e42890f4e3b9e051b8ce460a19b1c996))
* enhance CSV workflow test to validate output shapes and add error handling ([355e655](https://github.com/humlab-sead/sead_authority_service/commit/355e65559b95e8ef996fb079aee8f31c69635ac0))
* enhance drop_empty_rows to treat empty strings as NaN for improved data handling ([1fadccf](https://github.com/humlab-sead/sead_authority_service/commit/1fadccfce543a4de542ee21866075cd735f27b89))
* **entities:** enhance entity definitions with keys, columns, and drop_duplicates logic ([591cecc](https://github.com/humlab-sead/sead_authority_service/commit/591cecc8dd0fb1f286f89df54efe18b4ccae972a))
* enhance ForeignKeyConfig to resolve extra columns and add drop_remote_id option ([e8b4481](https://github.com/humlab-sead/sead_authority_service/commit/e8b448154e50ffdaaf9e4ff61934ce989480bfdc))
* enhance ForeignKeyConfig with constraints and tidy up code ([23588a1](https://github.com/humlab-sead/sead_authority_service/commit/23588a14d81239c0eedf73225bd05e75a7e75bc7))
* enhance ForeignKeyConfig with validation and add pending_columns property to TableConfig ([01fdd46](https://github.com/humlab-sead/sead_authority_service/commit/01fdd4690b87ed4598362cb71f6c5f7e8fccd5a8))
* **utility:** enhance get_subset docstring with detailed parameter descriptions and examples ([1d556c7](https://github.com/humlab-sead/sead_authority_service/commit/1d556c77fc874ca4408377f329f850716308fc56))
* **utility:** enhance get_subset function with extra column handling and improve error checking ([f9c40f3](https://github.com/humlab-sead/sead_authority_service/commit/f9c40f3299e5a71aef82eb07b2aa51afcdf66eda))
* **install:** enhance installation script with informative logging ([31f7590](https://github.com/humlab-sead/sead_authority_service/commit/31f7590f8952743e7d6326ba7921f4f332543ad5))
* enhance logging configuration by adding default log level parameter ([579a782](https://github.com/humlab-sead/sead_authority_service/commit/579a782a69d1e0e131e04cb20a7de5ad2adee5d4))
* **yml:** enhance method and result entities with additional columns and structure ([9d07c61](https://github.com/humlab-sead/sead_authority_service/commit/9d07c614ed6cc69e082a3beba747d004093115d9))
* enhance Python analysis settings for improved diagnostics and type checking ([f7a27b1](https://github.com/humlab-sead/sead_authority_service/commit/f7a27b11efe71a1701e7441129dd50337d2b6ebd))
* Enhance ReconciliationStrategy to load specification from YAML if not provided ([da20099](https://github.com/humlab-sead/sead_authority_service/commit/da20099e8a90c773dd11cb587852f8512d9669d9))
* **yaml:** enhance site_property_type with additional columns and values ([0409110](https://github.com/humlab-sead/sead_authority_service/commit/04091108ad06f82e5b3320f4b55d57af33dae348))
* enhance UCanAccessSqlLoader with jar file discovery and JVM management ([915c1b1](https://github.com/humlab-sead/sead_authority_service/commit/915c1b1ef17678b7403207af322ded442c47f48b))
* enhance utility functions with functional dependency check and improved docstrings ([aa45edd](https://github.com/humlab-sead/sead_authority_service/commit/aa45edd1de56cd2327e8bf05d2e27adf40aaf862))
* **foreign-key:** enhance validation for 'cross' join and local/remote key requirements ([0c236e0](https://github.com/humlab-sead/sead_authority_service/commit/0c236e01d58a55bfc1abc598d39d0c62bb18306b))
* enhance workflow functionality to support fixed data tables ([764f780](https://github.com/humlab-sead/sead_authority_service/commit/764f7808ebc13a5d5a83c2775366fb8fe5c5f4a8))
* Excel script for un-pivoting columns ([adb1d26](https://github.com/humlab-sead/sead_authority_service/commit/adb1d26c6a8a7ca4cb05160f20bbafca00309fa4))
* **config:** expand MCP configuration with detailed table specifications and retrieval settings ([ee7e9fb](https://github.com/humlab-sead/sead_authority_service/commit/ee7e9fb8d31127ae256d9ed6fe29791ca5da2e7a))
* **utility:** implement _rename_last_occurence function to rename last occurrence of columns ([f4609db](https://github.com/humlab-sead/sead_authority_service/commit/f4609db91c287073b2e1a53553de7c2ab022d8e1))
* **logging:** implement configurable logging with duplicate message filtering ([935bf91](https://github.com/humlab-sead/sead_authority_service/commit/935bf9199f12f74f4c45d18b2b7a8be6757946b7))
* implement dispatchers for data storage in ArbodatSurveyNormalizer ([2fe341d](https://github.com/humlab-sead/sead_authority_service/commit/2fe341dbd6a3f68ede9d55bf63c882ca1b4a7f60))
* Implement embedding population script for SEAD authority entities ([1d66964](https://github.com/humlab-sead/sead_authority_service/commit/1d66964489f62807afb6f945b8eef1a178e25f9e))
* implement feature type embeddings table and semantic search functions ([a9e0303](https://github.com/humlab-sead/sead_authority_service/commit/a9e0303c42d7bff020b791c3bb1a0d51b0993541))
* **loaders:** implement FileLoader and CsvLoader for CSV file handling ([8d32a28](https://github.com/humlab-sead/sead_authority_service/commit/8d32a286726f231813d81f183c588e857767e8f7))
* implement FixedLoader2 with column name resolution and value validation ([64b346d](https://github.com/humlab-sead/sead_authority_service/commit/64b346d2688cec56921a9f910f09181c19ab53ab))
* implement foreign key constraint validation for data linking ([1dc4a6f](https://github.com/humlab-sead/sead_authority_service/commit/1dc4a6f3e3f3ad1b9ee7b95a8b5f5febe7f4dbdc))
* implement ForeignKeyConfigSpecification and ForeignKeyDataSpecification for foreign key validation ([093484a](https://github.com/humlab-sead/sead_authority_service/commit/093484a4afc33b197d1427b3a628110883c02125))
* **mapping:** implement LinkToRemoteService for mapping local keys to remote identities and add unit tests ([9b057b2](https://github.com/humlab-sead/sead_authority_service/commit/9b057b24e700b2ca4a1704e769f736dcc9c74daf))
* **strategy:** implement RAG Hybrid Reconciliation Strategy with MCP integration ([fcce6f2](https://github.com/humlab-sead/sead_authority_service/commit/fcce6f267f4703f80e65991e74e5e185ded70084))
* implement replace_references utility function and add comprehensive tests ([5194317](https://github.com/humlab-sead/sead_authority_service/commit/5194317e70c654eac2738eb3d605511e59f95f82))
* Implement script to generate entity-specific SQL schema files from Jinja2 templates ([cc81d63](https://github.com/humlab-sead/sead_authority_service/commit/cc81d63d931aeca8efab278ac0e727fea1856844))
* **config:** Implement sub-configuration loading with [@include](https://github.com/include) notation ([023d187](https://github.com/humlab-sead/sead_authority_service/commit/023d187113c9187f4d0efca6ee5304a9d06f1540))
* implement unique utility function for deduplication and update ForeignKeyConfig to use it ([e5428d1](https://github.com/humlab-sead/sead_authority_service/commit/e5428d1367d799584dafb65ee54ae44384b51162))
* implemented translate using new fields metadata ([05c70c4](https://github.com/humlab-sead/sead_authority_service/commit/05c70c4982babd94269c89c728b1131b736fe613))
* **config:** include system_id in column reordering for TablesConfig ([f3fe98d](https://github.com/humlab-sead/sead_authority_service/commit/f3fe98d78b817f062d1a7f981171b0517c5dbb18))
* integrate resolve_specification for improved strategy initialization in GeoNamesReconciliationStrategy ([0023eed](https://github.com/humlab-sead/sead_authority_service/commit/0023eedce4914a4107d39d7f4a8f81ec201682cb))
* move drop_duplicate_rows and drop_empty_rows methods outside of class to module ([2c4f0e0](https://github.com/humlab-sead/sead_authority_service/commit/2c4f0e0b565b40dcabf71a5866d6b2a90e634869))
* move helper method get_subset to test file ([701c26a](https://github.com/humlab-sead/sead_authority_service/commit/701c26a9e79af95d9004a89111e8c9f6521080b5))
* **normalizer:** moved drop_fk_columns method logic to TableConfig ([a46fc57](https://github.com/humlab-sead/sead_authority_service/commit/a46fc5761038b6cfc06afcb9e23c69a4cd7a6ebf))
* **arbodat:** normalize site_coordinates to site_coordinate and add contact entities ([f59b9fc](https://github.com/humlab-sead/sead_authority_service/commit/f59b9fc2b258aea4da1d8c5ef7e6bb0f74899cb7))
* **ForeignKeyDataSpecification:** refactor check for missing remote keys in entity data ([6e99469](https://github.com/humlab-sead/sead_authority_service/commit/6e994698c5ccde809a3ac5ab95cc818aac3ddcb8))
* **normalizer:** refactor column reordering logic to use reorder_columns method ([f50d2da](https://github.com/humlab-sead/sead_authority_service/commit/f50d2dadca7145c59bd4dfbdf10b0139c733e83a))
* **tests:** refactor extra_columns handling in ForeignKeyConfig tests for clarity and consistency ([b4818e9](https://github.com/humlab-sead/sead_authority_service/commit/b4818e917504bf3692d4017abc2c2bdf463c2e46))
* **main:** refactor main function to be asynchronous and await workflow execution ([11ee4a6](https://github.com/humlab-sead/sead_authority_service/commit/11ee4a626cc33d0445cacb72f8ca63a534a1be67))
* **normalizer:** refactor normalization process to use FixedLoader and SqlLoader for data extraction ([6b644e4](https://github.com/humlab-sead/sead_authority_service/commit/6b644e44d2bec632f1f49a4602c530aab3d386ff))
* refactor normalization process to use SubsetService for data extraction ([b7ab8f0](https://github.com/humlab-sead/sead_authority_service/commit/b7ab8f078f347165dd575e653591d84b4ba4c177))
* **normalizer:** refactor resolve_source method to support async loading from FixedLoader and SqlLoader ([506b2be](https://github.com/humlab-sead/sead_authority_service/commit/506b2be13c9ef6072910e6636643624ec221c4e8))
* **loader:** refactor SQL loading mechanism and add support for multiple data sources ([d5d3f6a](https://github.com/humlab-sead/sead_authority_service/commit/d5d3f6a60a50811963a63dd1e054bd8020dbef92))
* refactor subset extraction by adding a  SubsetService, split logic into smaller methods ([852c2f9](https://github.com/humlab-sead/sead_authority_service/commit/852c2f906a8cf7b0a7ffc9955e70dbf0ce038c1b))
* refactor UCanAccessSqlLoader to use synchronous SQL execution in read_sql method ([99acae3](https://github.com/humlab-sead/sead_authority_service/commit/99acae3cc2f3481d759d797fc899c7a873999c36))
* remove authority schema and related extensions from installation script ([4083c4d](https://github.com/humlab-sead/sead_authority_service/commit/4083c4d34ca0bd6d4b853b0c80159dc91a8ae6eb))
* remove commented-out dataset_contact entity and related references for clarity ([93df8f9](https://github.com/humlab-sead/sead_authority_service/commit/93df8f9e6ea3f2a552c13bdda4a7390fc6a653ca))
* remove drop_duplicates option from dimension entity in arbodat.yml ([e36bbf3](https://github.com/humlab-sead/sead_authority_service/commit/e36bbf3bf6f06af47de9162faa898b69fd7da5e6))
* remove redundant schema and function definitions from authority SQL script ([db3ac8d](https://github.com/humlab-sead/sead_authority_service/commit/db3ac8d02228e7e83c236cb72d4eca47e657a28b))
* rename arbodat data options configuration file ([bed62f5](https://github.com/humlab-sead/sead_authority_service/commit/bed62f5c0cb875feedd14e3b5fa6ca6b4938f1cd))
* Rename fuzzy_label_sql to fuzzy_find_sql for consistency across SQL queries ([0439335](https://github.com/humlab-sead/sead_authority_service/commit/04393359e5a23f20954f92a26c86ef9005b4f9fc))
* rename link_entity parameter to table_store instead of data ([45235f9](https://github.com/humlab-sead/sead_authority_service/commit/45235f96a276a89733c143597e98b22f7afa87a2))
* **loader:** rename sql_loader.py to database_loders.py ([cec1a77](https://github.com/humlab-sead/sead_authority_service/commit/cec1a77bcd9884c5dc67e2bc4006a925255636b0))
* **yml:** rename text_use_categories to taxa_use_categories for clarity ([7d218fa](https://github.com/humlab-sead/sead_authority_service/commit/7d218fa1f24695596ce6d3150e85bea12ede0e8e))
* renamed fixed.py to create_fixed.py ([03e0daa](https://github.com/humlab-sead/sead_authority_service/commit/03e0daa4c22852dfcc28326474ce7e56a81148fd))
* reorganize sample_method entity definition for clarity and consistency ([e706ece](https://github.com/humlab-sead/sead_authority_service/commit/e706ece1d71c30b4be97133fdc85589546c85341))
* simplify drop_duplicates configuration in ForeignKeyConfig and TableConfig, improving clarity and consistency ([6e864cf](https://github.com/humlab-sead/sead_authority_service/commit/6e864cf55d5ed7946e8cc0b7ef66acb1a45440de))
* streamline append configuration handling in TableConfig ([7bc8d2b](https://github.com/humlab-sead/sead_authority_service/commit/7bc8d2bf3d5613cf7cb7db93669b658c0202808b))
* streamline drop_duplicates configuration in arbodat.yml and add site_coordinates entity ([cce9947](https://github.com/humlab-sead/sead_authority_service/commit/cce9947bcf782a0d82ca4c35854b1aeadc4ab97b))
* **arbodat:** update arbodat-normalize target to use CSV output and include env file ([20e6f08](https://github.com/humlab-sead/sead_authority_service/commit/20e6f08615fd1b3137fabd144de9bd1c35ba11b5))
* update arbodat.yml to include new data source options for arbodat ([5ffa81b](https://github.com/humlab-sead/sead_authority_service/commit/5ffa81b5a40864765a0f8c07af0005396ea93e47))
* update arbodat.yml with new entity constraints and clean up comments ([b4eeae3](https://github.com/humlab-sead/sead_authority_service/commit/b4eeae3e347709c9719c6f8a33f55db32bd27813))
* **translate:** update column name translation logic to prevent overwriting existing names ([a4592ca](https://github.com/humlab-sead/sead_authority_service/commit/a4592cad08dab99d35c49485ba81e2c06d96cdb7))
* update cultural group and sample data files with new entries and improved structure ([b435b09](https://github.com/humlab-sead/sead_authority_service/commit/b435b092421dbcde5ffe9849f13ebfa4830569c9))
* update id_vars to use value reference and add drop_empty_rows for sample_cultural_group ([9d50b74](https://github.com/humlab-sead/sead_authority_service/commit/9d50b7476e990d94e05a62d87c0dea303e6a0565))
* update main function to improve input handling and add new options for translation and foreign key management ([4f71f48](https://github.com/humlab-sead/sead_authority_service/commit/4f71f482d0c612d9ef3972de875b841987b9a5af))
* **config:** Update MCP configuration with enhanced retrieval and table specifications ([bebd7b2](https://github.com/humlab-sead/sead_authority_service/commit/bebd7b267df6b112c126039276a8cff021e36a17))
* update UCanAccessSqlLoader to use context manager for cursor and improve file paths in configuration ([bde832e](https://github.com/humlab-sead/sead_authority_service/commit/bde832e98f487f2c2c4201d556346c6d6edfb7ef))
* update UnnestConfig and ForeignKeyConfig tests to allow missing id_vars and value_vars, and add extra_columns handling ([1563275](https://github.com/humlab-sead/sead_authority_service/commit/1563275f0cbcb6c9d3eecfdf9de9cf585fb8abd4))

# [1.2.0](https://github.com/humlab-sead/sead_authority_service/compare/v1.1.0...v1.2.0) (2025-10-24)


### Bug Fixes

* **docs:** update text editor commands from nano to vi in QUICKSTART.md ([3cf9bd6](https://github.com/humlab-sead/sead_authority_service/commit/3cf9bd6891c219b75c4f63382aae189acb21e4ad))


### Features

* **docker:** add development and production Docker Compose configurations ([d7709fe](https://github.com/humlab-sead/sead_authority_service/commit/d7709fe9c4734c314a6ece661ca4c97bb05c0366))

# [1.1.0](https://github.com/humlab-sead/sead_authority_service/compare/v1.0.0...v1.1.0) (2025-10-24)


### Features

* **docs:** consolidated comprehensive CI/CD performance analysis and optimization guide ([934e900](https://github.com/humlab-sead/sead_authority_service/commit/934e90036b27fd2ed2f2cb2d1bbc4962d9e7f79b))
