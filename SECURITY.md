# Security Policy

- Do not open issues with secrets or personal data, starting with your exact location: coordinates, maps, and panoramas or screenshots of your skyline, which can be matched against elevation data to find the place.
- If you discover a vulnerability, please open a private security advisory or contact the maintainer.
- The location is stored by Home Assistant in the config entry and only used locally. The elevation tiles are downloaded from a public Amazon S3 bucket, whose requests only carry the names of the one-degree tiles around the location.
- The SVG images hold only numbers, colors built from integers and escaped text: no script and no link to another site, since Home Assistant serves them on its own origin.
- Diagnostics files round the location to 0.1°, the observer altitude to 100 m and the positions of the sun and the moon to 0.1°, and list no tile names. Review the file before attaching it to a public issue.
