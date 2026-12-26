import crest from '../assets/crest.webp';
import { ADMIN, PROJECT } from '../project';
import { useStore } from '../store';
import classes from './AboutView.module.css';
import { ContactList, EMAIL, PROFILES } from './ContactList';
import { useGroups } from './TechniqueNav';

export function AboutView() {
  const groups = useGroups();
  const count = useStore((state) => state.operations.length);
  const setOperation = useStore((state) => state.setOperation);
  const setView = useStore((state) => state.setView);

  return (
    <article className={classes.page}>
      <header className={classes.header}>
        <img src={crest} alt="Crest of Lahore Garrison University" width={128} height={128} />
        <div>
          <p className={classes.university}>{PROJECT.university}</p>
          <h1>{PROJECT.title}</h1>
          <p className={classes.course}>
            {PROJECT.course}, {PROJECT.class}
            <br />
            {PROJECT.department}
          </p>
        </div>
      </header>

      <section>
        <h2>About the project</h2>
        <div>
          <p>
            This application was created for educational purposes to provide practical, hands-on
            examples of how digital images are processed. It applies {count} image processing
            techniques to any photo and displays the processed result alongside the original,
            complete with their histograms and quantitative measurements for easy comparison.
          </p>
          <p>
            It is also meant for teaching. The page <em>How it works</em> takes a single pixel of a
            real image and works out its new value step by step, with the numbers that the
            technique really used.
          </p>
        </div>
      </section>

      <section>
        <h2>Techniques</h2>
        <dl className={classes.techniques}>
          {groups.map(([group, operations]) => (
            <div key={group}>
              <dt>{group}</dt>
              {operations.map(({ id, name }) => (
                <dd key={id}>
                  <button
                    type="button"
                    onClick={() => {
                      setOperation(id);
                      setView('explain');
                    }}
                  >
                    {name}
                  </button>
                </dd>
              ))}
            </div>
          ))}
        </dl>
      </section>

      <section>
        <h2>About the developer</h2>
        <div className={classes.developer}>
          <p>{ADMIN.name}</p>
          <ContactList contacts={[EMAIL, ...PROFILES]} />
        </div>
      </section>
    </article>
  );
}
