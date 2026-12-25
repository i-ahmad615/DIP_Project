import crest from '../assets/crest.webp';
import { INSTRUCTORS, MEMBERS, PROJECT } from '../project';
import { useStore } from '../store';
import classes from './AboutView.module.css';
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
            This application was made as the term project for the course {PROJECT.course} at{' '}
            {PROJECT.university}. It applies {count} techniques to any photo and shows the result
            next to the original, with the histogram and the measurements of both.
          </p>
          <p>
            It is also meant for teaching. The page <em>How it works</em> takes a single pixel of a
            real image and works out its new value step by step, with the numbers that the
            technique really used.
          </p>
        </div>
      </section>

      <section>
        <h2>Group members</h2>
        <table className={classes.people}>
          <tbody>
            {MEMBERS.map(({ name, roll }) => (
              <tr key={roll}>
                <th scope="row">{name}</th>
                <td className="tabular">{roll}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section>
        <h2>Instructors</h2>
        <table className={classes.people}>
          <tbody>
            {INSTRUCTORS.map(({ name, part }) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                <td>{part}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section>
        <h2>Acknowledgment</h2>
        <div>
          <p>
            We want to thank our highly respectable instructors, Mr. Rizwan Rasheed for the lab and
            Aisha Riaz for the theory, for the constant assistance, technical advice, and motivation
            they gave us throughout the semester. Their systematic approach to teaching digital
            image processing, along with their insightful guidance from the proposal stage to the
            final system, has helped us build a technically sound project.
          </p>
          <p>
            We also want to thank {PROJECT.university} for offering us a learning environment that
            enabled us to complete our project successfully.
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
    </article>
  );
}
