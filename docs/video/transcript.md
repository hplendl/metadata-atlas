# Metadata Atlas video transcript

Metadata Atlas is a free, open-source tool that maps everything inside an ArcGIS enterprise. It shows what depends on what, how complete the metadata is, and when each piece of the stack reaches end of support. It's written in Python, it doesn't need ArcPy, and it's public on GitHub under an MIT license.

Let's start with the problem it solves. In most organizations, Portal and ArcGIS Server grow for years. Apps get built on web maps, web maps pull in layers, layers point to services, and services sit on servers and databases that someone set up long ago. Over time the metadata thins out or disappears altogether. Nobody remembers who owns a dataset, where it came from, why it exists, or when it was last updated. When a server needs an upgrade or a database goes out of support, nobody can say which apps will break. That's the metadata void, and Metadata Atlas is built to fill it.

Here's how you use it, step by step.

First, you install it. You clone the repository, set up a Python environment, and install the package. To try it out, you can run it against a public Esri sample with no credentials at all.

Second, you point it at your own environments. A single configuration file can hold development, test and production, each with its own Portal and ArcGIS Server sites. Usernames, passwords and tokens stay out of that file. They come from environment variables or a prompt.

Third, you run the crawl. The crawler only reads, using GET requests, and it never changes an item. It walks your Portal items, including web apps, Experience Builder apps, dashboards, web maps and service items. It also walks the Server directories, meaning folders, services and layers. With admin access, it goes further and picks up machines, software versions and registered data stores.

Fourth, you open the report. The crawl produces a standalone HTML report that works offline. It has a searchable table, a list of what each item uses and what uses it, and an interactive dependency graph. That graph traces the chain from an app to its web map, to its layers, to the service, to the server, and down to the database or machine when those are visible. It also flags broken links, such as dead URLs, deleted or inaccessible items, and mixed HTTP and HTTPS.

Fifth, you close the metadata gaps. Every item is scored, and four required fields come first: last update, data owner, source, and purpose of data. The data owner is the business steward, which is kept separate from the portal account that happens to own the item. Atlas exports a gap spreadsheet you can edit. A suggest step can draft the purpose, source, summary and tags for you, but every draft is marked for review and nothing is applied automatically.

Sixth, you write it back. The apply command shows a field-by-field preview of the changes by default. Only when you add the apply flag does it write to item info and to ArcGIS metadata XML, using Esri's own metadata structure so the content can later be exported to ISO standards.

There's also the lifecycle side. Atlas carries an end-of-support catalog drawn from official vendor pages for ArcGIS Enterprise, Pro, Windows Server, the major databases, .NET, Java, Python, web servers and more. Each node gets its own end-of-support date, along with the earliest date of anything beneath it, so an app shows the soonest risk anywhere in its chain. It also flags operating system and database pairings that Esri doesn't list as supported. Where no official date exists, the field stays blank rather than guessed.

You can also tag items by segment, such as electric distribution, gas transmission or fiber, with rules you configure. That's handy for utilities and anyone else who splits their data the same way.

So in short, Metadata Atlas turns a sprawling GIS enterprise into a map you can read. It tells you who owns what, where it came from, why it exists, what depends on it, and how long it has left. It's safe by default, it's open for anyone to use, and contributions are welcome.
